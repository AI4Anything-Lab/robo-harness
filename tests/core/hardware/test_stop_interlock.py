from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import UTC, datetime

import pytest

from vibe.core.hardware import (
    DeterministicSimulatorAdapter,
    HardwareCommand,
    HardwareRuntime,
    HardwareRuntimeError,
    StopReceipt,
)
from vibe.core.tools.base import InvokeContext, ToolError
from vibe.core.tools.builtins.robo import (
    RoboRunPolicy,
    RoboRunPolicyArgs,
    RoboRunPolicyConfig,
    RoboStop,
    RoboStopArgs,
    RoboStopConfig,
    RoboStopResult,
)


class StopFaultAdapter(DeterministicSimulatorAdapter):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        self.started = asyncio.Event()
        self.finish = asyncio.Event()
        self.actions = []

    async def stop(self, device_id, reason):
        if reason == "operator":
            self.started.set()
            if self.mode == "pending":
                await self.finish.wait()
            elif self.mode == "nack":
                return StopReceipt(
                    device_id=device_id,
                    acknowledged=False,
                    observed_at=datetime.now(UTC),
                    message="injected negative ACK",
                )
            elif self.mode == "error":
                raise RuntimeError("transport failed")
        return await super().stop(device_id, reason)

    async def execute(self, command):
        self.actions.append(command.action)
        return await super().execute(command)


async def armed_runtime(adapter):
    runtime = HardwareRuntime(adapters=[adapter], global_stop_timeout_seconds=0.03)
    await runtime.connect("sim-arm-1", run_id="test")
    lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="test")
    await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
    return runtime, lease


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["nack", "error", "pending", "cancel", "timeout"])
async def test_stop_blocks_new_control_until_confirmed(mode):
    adapter = StopFaultAdapter("pending" if mode in {"cancel", "timeout"} else mode)
    runtime, lease = await armed_runtime(adapter)
    stopping = asyncio.create_task(
        runtime.stop_all(reason="operator", run_id="test")
        if mode == "timeout"
        else runtime.stop("sim-arm-1", reason="operator", run_id="test")
    )
    try:
        await adapter.started.wait()
        if mode == "cancel":
            stopping.cancel()
        if mode != "pending":
            with suppress(HardwareRuntimeError, asyncio.CancelledError):
                await stopping
        for operation in (
            lambda: runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            ),
            lambda: runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test"),
            lambda: runtime.acquire_lease("sim-arm-1", owner="new", run_id="test"),
            lambda: runtime.connect("sim-arm-1", run_id="test"),
        ):
            with pytest.raises(HardwareRuntimeError) as error:
                await operation()
            assert error.value.code == "stop_required"
        assert not adapter.actions
        adapter.finish.set()
        with suppress(HardwareRuntimeError, asyncio.CancelledError):
            await stopping
        assert (
            await runtime.stop_all(reason="retry stop", run_id="test")
        ).all_acknowledged
        if "sim-arm-1" not in runtime.connected_device_ids:
            await runtime.connect("sim-arm-1", run_id="test")
        fresh = await runtime.acquire_lease("sim-arm-1", owner="new", run_id="test")
        assert fresh.lease_id != lease.lease_id
        await runtime.arm("sim-arm-1", lease_id=fresh.lease_id, run_id="test")
        with pytest.raises(HardwareRuntimeError):
            await runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            )
        assert (
            await runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=fresh.lease_id, action="home"
                ),
                run_id="test",
            )
        ).status == "completed"
    finally:
        adapter.finish.set()
        with suppress(HardwareRuntimeError, asyncio.CancelledError):
            await stopping
        await runtime.aclose()


@pytest.mark.asyncio
async def test_concurrent_stop_does_not_unlock_a_pending_stop():
    adapter = StopFaultAdapter("pending")
    runtime, _ = await armed_runtime(adapter)
    first = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="test")
    )
    try:
        await adapter.started.wait()
        assert (
            await runtime.stop("sim-arm-1", reason="second", run_id="test")
        ).acknowledged
        with pytest.raises(HardwareRuntimeError) as error:
            await runtime.acquire_lease("sim-arm-1", owner="new", run_id="test")
        assert error.value.code == "stop_required"
        adapter.finish.set()
        assert (await first).acknowledged
        await runtime.acquire_lease("sim-arm-1", owner="new", run_id="test")
    finally:
        adapter.finish.set()
        await first
        await runtime.aclose()


@pytest.mark.asyncio
async def test_policy_tool_cannot_move_after_negative_stop_ack(tmp_path):
    adapter = StopFaultAdapter("nack")
    runtime, lease = await armed_runtime(adapter)
    ctx = InvokeContext(
        tool_call_id="test", hardware_runtime=runtime, session_dir=tmp_path
    )
    try:
        stop = RoboStop.from_config(lambda: RoboStopConfig())
        results = [
            r
            async for r in stop.run(
                RoboStopArgs(device_id="sim-arm-1", reason="operator"), ctx
            )
        ]
        result = results[-1]
        assert isinstance(result, RoboStopResult)
        assert not result.receipt.acknowledged
        policy = RoboRunPolicy.from_config(lambda: RoboRunPolicyConfig())
        with pytest.raises(ToolError):
            _ = [
                r
                async for r in policy.run(
                    RoboRunPolicyArgs(
                        device_id="sim-arm-1", lease_id=lease.lease_id, code="home()"
                    ),
                    ctx,
                )
            ]
        assert not adapter.actions
    finally:
        await runtime.aclose()


class PartialConnectAdapter(DeterministicSimulatorAdapter):
    def __init__(self, mode="pending"):
        super().__init__()
        self.opened = asyncio.Event()
        self.stop_reasons = []
        self.delay = True
        self.mode = mode

    async def connect(self, device_id):
        snapshot = await super().connect(device_id)
        self.opened.set()
        if self.mode == "error":
            raise RuntimeError("reply failed after opening connection")
        if self.delay:
            await asyncio.Event().wait()
        return snapshot

    async def stop(self, device_id, reason):
        self.stop_reasons.append(reason)
        return await super().stop(device_id, reason)


@pytest.mark.asyncio
@pytest.mark.parametrize("cleanup", ["global", "bounded", "close"])
@pytest.mark.parametrize("failure", ["cancel", "timeout", "error"])
async def test_cancelled_partial_connection_remains_a_cleanup_target(cleanup, failure):
    adapter = PartialConnectAdapter(failure)
    runtime = HardwareRuntime(adapters=[adapter])

    async def connect():
        async with asyncio.timeout(0.02 if failure == "timeout" else None):
            await runtime.connect("sim-arm-1", run_id="test")

    task = asyncio.create_task(connect())
    try:
        await adapter.opened.wait()
        if failure == "cancel":
            task.cancel()
        expected = {
            "cancel": asyncio.CancelledError,
            "timeout": TimeoutError,
            "error": HardwareRuntimeError,
        }[failure]
        with pytest.raises(expected):
            await task
        assert not runtime.connected_device_ids
        if cleanup == "global":
            report = await runtime.stop_all(reason="operator", run_id="test")
            assert report.all_acknowledged
            assert [r.device_id for r in report.receipts] == ["sim-arm-1"]
        elif cleanup == "bounded":
            report = await runtime.bounded_cleanup()
            devices = report["devices"]
            assert isinstance(devices, dict)
            assert devices["sim-arm-1"]["stop"]["acknowledged"]
        else:
            await runtime.aclose()
        assert adapter.stop_reasons
        if cleanup != "close":
            adapter.delay = False
            adapter.mode = "ready"
            await runtime.connect("sim-arm-1", run_id="test")
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await runtime.aclose()


@pytest.mark.asyncio
async def test_stop_blocks_control_before_trace_write_finishes(monkeypatch):
    adapter = StopFaultAdapter("pending")
    runtime, lease = await armed_runtime(adapter)
    begun, finish = asyncio.Event(), asyncio.Event()
    original = runtime._record

    async def delayed_record(run_id, kind, **kwargs):
        if kind == "stop_requested":
            begun.set()
            await finish.wait()
        await original(run_id, kind, **kwargs)

    monkeypatch.setattr(runtime, "_record", delayed_record)
    task = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="test")
    )
    try:
        await begun.wait()
        with pytest.raises(HardwareRuntimeError) as error:
            await runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            )
        assert error.value.code == "stop_required"
        assert not adapter.actions
    finally:
        finish.set()
        adapter.finish.set()
        await task
        await runtime.aclose()


@pytest.mark.asyncio
async def test_cancelled_connection_stays_target_after_failed_stop(monkeypatch):
    adapter = PartialConnectAdapter()
    runtime = HardwareRuntime(adapters=[adapter])
    task = asyncio.create_task(runtime.connect("sim-arm-1", run_id="test"))
    try:
        await adapter.opened.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        original = adapter.stop

        async def nack(device_id, reason):
            return StopReceipt(
                device_id=device_id,
                acknowledged=False,
                observed_at=datetime.now(UTC),
                message="unconfirmed",
            )

        monkeypatch.setattr(adapter, "stop", nack)
        report = await runtime.stop_all(reason="first", run_id="test")
        assert not report.all_acknowledged
        with pytest.raises(HardwareRuntimeError) as error:
            await runtime.connect("sim-arm-1", run_id="test")
        assert error.value.code == "stop_required"
        monkeypatch.setattr(adapter, "stop", original)
        report = await runtime.stop_all(reason="second", run_id="test")
        assert report.all_acknowledged
        assert len(report.receipts) == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await runtime.aclose()
