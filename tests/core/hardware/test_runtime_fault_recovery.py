from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from vibe.core.hardware import (
    CommandStatus,
    DeterministicSimulatorAdapter,
    HardwareCommand,
    HardwareRuntime,
    HardwareRuntimeError,
    StopReceipt,
)


class FakeUncertainAdapter(DeterministicSimulatorAdapter):
    def __init__(self, failure: str, stop_mode: str) -> None:
        super().__init__()
        self.failure = failure
        self.stop_mode = stop_mode
        self.executions = 0
        self.stops = 0
        self.stop_started = asyncio.Event()
        self.finish_stop = asyncio.Event()

    async def execute(self, command):
        self.executions += 1
        if self.executions == 1 and self.failure == "cancel":
            raise asyncio.CancelledError
        if self.executions == 1 and self.failure == "error":
            raise OSError("synthetic lost reply after dispatch")
        receipt = await super().execute(command)
        if self.executions == 1:
            return receipt.model_copy(update={"status": CommandStatus.UNKNOWN})
        return receipt

    async def stop(self, device_id, reason):
        self.stops += 1
        self.stop_started.set()
        if self.stop_mode == "pending":
            await self.finish_stop.wait()
        if self.stop_mode == "cancel":
            raise asyncio.CancelledError
        if self.stop_mode == "error":
            raise OSError("synthetic stop transport failure")
        if self.stop_mode == "nack":
            return StopReceipt(
                device_id=device_id,
                acknowledged=False,
                observed_at=datetime.now(UTC),
                message="synthetic unconfirmed stop",
            )
        return await super().stop(device_id, reason)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["error", "unknown", "cancel"])
@pytest.mark.parametrize("stop_mode", ["ack", "nack", "error", "pending", "cancel"])
async def test_uncertain_execution_revokes_control_until_ack_and_fresh_lease(
    failure, stop_mode
):
    adapter = FakeUncertainAdapter(failure, stop_mode)
    runtime = HardwareRuntime(adapters=[adapter], global_stop_timeout_seconds=0.03)
    await runtime.connect("sim-arm-1", run_id="fault")
    lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="fault")
    await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="fault")
    command = HardwareCommand(
        device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
    )
    try:
        if failure == "cancel":
            with pytest.raises(asyncio.CancelledError):
                await runtime.execute(command, run_id="fault")
        elif failure == "error":
            with pytest.raises(HardwareRuntimeError) as error:
                await runtime.execute(command, run_id="fault")
            assert error.value.code == "adapter_error"
        else:
            assert (await runtime.execute(command, run_id="fault")).status == "unknown"
        assert adapter.stops == 1
        with pytest.raises(HardwareRuntimeError):
            await runtime.execute(command, run_id="fault")
        assert adapter.executions == 1
        if stop_mode != "ack":
            with pytest.raises(HardwareRuntimeError) as blocked:
                await runtime.acquire_lease("sim-arm-1", owner="new", run_id="fault")
            assert blocked.value.code == "stop_required"
        adapter.stop_mode = "ack"
        adapter.finish_stop.set()
        assert (
            await runtime.stop_all(reason="operator retry", run_id="fault")
        ).all_acknowledged
        if "sim-arm-1" not in runtime.connected_device_ids:
            await runtime.connect("sim-arm-1", run_id="fault")
        fresh = await runtime.acquire_lease("sim-arm-1", owner="new", run_id="fault")
        await runtime.arm("sim-arm-1", lease_id=fresh.lease_id, run_id="fault")
        assert fresh.lease_id != lease.lease_id
        with pytest.raises(HardwareRuntimeError):
            await runtime.execute(command, run_id="fault")
        result = await runtime.execute(
            command.model_copy(update={"lease_id": fresh.lease_id}), run_id="fault"
        )
        assert result.status == "completed"
        assert adapter.executions == 2
    finally:
        adapter.stop_mode = "ack"
        adapter.finish_stop.set()
        await runtime.aclose()


class FakeClosingAdapter(DeterministicSimulatorAdapter):
    def __init__(self, operation: str, failure: str = "timeout") -> None:
        super().__init__()
        self.operation = operation
        self.failure = failure
        self.entered = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.close_called = False

    async def _block(self):
        self.entered.set()
        try:
            if self.failure == "error":
                raise HardwareRuntimeError(
                    "synthetic-private-data", code="synthetic-private-data"
                )
            if self.failure == "cancel":
                raise asyncio.CancelledError
            await asyncio.Event().wait()
        finally:
            self.cancelled.set()

    async def disconnect(self, device_id):
        if self.operation == "disconnect":
            await self._block()
        await super().disconnect(device_id)

    async def aclose(self):
        self.close_called = True
        if self.operation == "aclose":
            await self._block()
        await super().aclose()


class FakeOtherAdapter(DeterministicSimulatorAdapter):
    def __init__(self) -> None:
        super().__init__(adapter_id="other")
        self.closed = False

    async def discover(self):
        return []

    async def aclose(self):
        self.closed = True
        await super().aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["disconnect", "aclose"])
@pytest.mark.parametrize("failure", ["timeout", "error", "cancel"])
async def test_close_bounds_driver_wait_and_continues_other_adapter(
    operation, failure, caplog
):
    adapter = FakeClosingAdapter(operation, failure)
    other = FakeOtherAdapter()
    runtime = HardwareRuntime(
        adapters=[adapter, other], global_stop_timeout_seconds=0.03
    )
    await runtime.connect("sim-arm-1", run_id="close")
    async with asyncio.timeout(0.5):
        await runtime.aclose()
    assert adapter.cancelled.is_set()
    assert adapter.close_called
    assert other.closed
    assert not runtime.connected_device_ids
    assert any(operation in key for key in runtime.close_failures)
    expected = {
        "timeout": "TimeoutError",
        "error": "adapter_error",
        "cancel": "CancelledError",
    }
    assert set(runtime.close_failures.values()) == {expected[failure]}
    assert "synthetic-private-data" not in str(runtime.close_failures)
    assert "synthetic-private-data" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["error", "unknown"])
async def test_control_is_blocked_during_uncertain_stop_and_cancellation(failure):
    adapter = FakeUncertainAdapter(failure, "pending")
    runtime = HardwareRuntime(adapters=[adapter], global_stop_timeout_seconds=0.03)
    await runtime.connect("sim-arm-1", run_id="cancel")
    lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="cancel")
    await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="cancel")
    command = HardwareCommand(
        device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
    )
    running = asyncio.create_task(runtime.execute(command, run_id="cancel"))
    try:
        await adapter.stop_started.wait()
        with pytest.raises(HardwareRuntimeError) as blocked:
            await runtime.execute(command, run_id="cancel")
        assert blocked.value.code == "stop_required"
        running.cancel()
        # Cancellation must not convert bounded fault-stop into an unbounded stop.
        done, _ = await asyncio.wait({running}, timeout=0.3)
        assert running in done, (
            "Cancelling fault-stop must return within the stop allowance"
        )
        with pytest.raises(asyncio.CancelledError):
            await running
        with pytest.raises(HardwareRuntimeError) as blocked:
            await runtime.acquire_lease("sim-arm-1", owner="new", run_id="cancel")
        assert blocked.value.code == "stop_required"
        assert adapter.executions == 1
    finally:
        adapter.stop_mode = "ack"
        adapter.finish_stop.set()
        await runtime.aclose()
