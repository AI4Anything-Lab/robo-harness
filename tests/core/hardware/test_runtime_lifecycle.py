from __future__ import annotations

import asyncio
from contextlib import suppress

import pytest

from vibe.core.hardware import (
    DeterministicSimulatorAdapter,
    HardwareCommand,
    HardwareRuntime,
    HardwareRuntimeError,
)


class LifecycleAdapter(DeterministicSimulatorAdapter):
    def __init__(self):
        super().__init__()
        self.arm_fault: str | None = None
        self.stop_fault: str | None = None
        self.stops = 0
        self.actions = 0
        self.closes = 0
        self.closing = asyncio.Event()
        self.finish_stop = asyncio.Event()
        self.block_close = False

    async def arm(self, device_id):
        if self.arm_fault == "error":
            raise RuntimeError("arm transport failure")
        if self.arm_fault == "cancel":
            raise asyncio.CancelledError
        return await super().arm(device_id)

    async def stop(self, device_id, reason):
        self.stops += 1
        if self.block_close:
            self.closing.set()
            await self.finish_stop.wait()
        if self.stop_fault == "timeout":
            await asyncio.Event().wait()
        if self.stop_fault == "cancel":
            raise asyncio.CancelledError
        receipt = await super().stop(device_id, reason)
        if self.stop_fault == "nack":
            return receipt.model_copy(update={"acknowledged": False})
        return receipt

    async def execute(self, command):
        self.actions += 1
        return await super().execute(command)

    async def aclose(self):
        self.closes += 1
        await super().aclose()


async def ready(adapter):
    runtime = HardwareRuntime(adapters=[adapter], global_stop_timeout_seconds=0.03)
    await runtime.connect("sim-arm-1", run_id="test")
    lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="test")
    await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
    return runtime, lease


@pytest.mark.asyncio
@pytest.mark.parametrize("arm_fault", ["error", "cancel"])
@pytest.mark.parametrize("stop_fault", [None, "nack", "timeout", "cancel"])
async def test_dispatched_rearm_failure_revokes_old_control(arm_fault, stop_fault):
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    try:
        adapter.arm_fault, adapter.stop_fault = arm_fault, stop_fault
        expected = (
            HardwareRuntimeError if arm_fault == "error" else asyncio.CancelledError
        )
        with pytest.raises(expected):
            await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        assert 1 <= adapter.stops <= 2
        with pytest.raises(HardwareRuntimeError):
            await runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            )
        assert adapter.actions == 0
        if stop_fault:
            with pytest.raises(HardwareRuntimeError, match="confirmed stop"):
                await runtime.acquire_lease("sim-arm-1", owner="fresh", run_id="test")
        adapter.arm_fault = adapter.stop_fault = None
        await runtime.stop("sim-arm-1", reason="recovery", run_id="test")
        if "sim-arm-1" not in runtime.connected_device_ids:
            await runtime.connect("sim-arm-1", run_id="test")
        fresh = await runtime.acquire_lease("sim-arm-1", owner="fresh", run_id="test")
        await runtime.arm("sim-arm-1", lease_id=fresh.lease_id, run_id="test")
    finally:
        adapter.arm_fault = adapter.stop_fault = None
        await runtime.aclose()


@pytest.mark.asyncio
async def test_close_seals_control_before_awaiting_driver_and_is_idempotent():
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    adapter.block_close = True
    closing = asyncio.create_task(runtime.aclose())
    try:
        await adapter.closing.wait()
        for operation in (
            lambda: runtime.connect("sim-arm-1", run_id="test"),
            lambda: runtime.acquire_lease("sim-arm-1", owner="test", run_id="test"),
            lambda: runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test"),
            lambda: runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            ),
        ):
            with pytest.raises(HardwareRuntimeError) as error:
                await operation()
            assert error.value.code == "runtime_closed"
        assert adapter.actions == 0
    finally:
        adapter.finish_stop.set()
        await closing
        await runtime.aclose()
    assert adapter.closes == 1
    with pytest.raises(HardwareRuntimeError) as error:
        await runtime.connect("sim-arm-1", run_id="test")
    assert error.value.code == "runtime_closed"


@pytest.mark.asyncio
async def test_cancelled_close_can_finish_cleanup_but_cannot_reopen_control():
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    adapter.block_close = True
    closing = asyncio.create_task(runtime.aclose())
    await adapter.closing.wait()
    closing.cancel()
    with suppress(asyncio.CancelledError):
        await closing
    try:
        with pytest.raises(HardwareRuntimeError) as error:
            await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        assert error.value.code == "runtime_closed"
    finally:
        adapter.finish_stop.set()
        await runtime.aclose()
    assert adapter.closes == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["arm", "execute"])
async def test_close_wins_before_reserved_control_dispatch(operation, monkeypatch):
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    reserved = asyncio.Event()
    proceed = asyncio.Event()
    original = runtime._record

    async def record(run_id, kind, **kwargs):
        if kind == ("arm_requested" if operation == "arm" else "command_started"):
            reserved.set()
            await proceed.wait()
        await original(run_id, kind, **kwargs)

    monkeypatch.setattr(runtime, "_record", record)
    call = (
        runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        if operation == "arm"
        else runtime.execute(
            HardwareCommand(
                device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
            ),
            run_id="test",
        )
    )
    task = asyncio.create_task(call)
    try:
        await reserved.wait()
        await asyncio.gather(runtime.aclose(), runtime.aclose())
        proceed.set()
        with pytest.raises(HardwareRuntimeError) as error:
            await task
        assert error.value.code in {"runtime_closed", "stopped_before_start"}
        assert adapter.actions == 0
        assert adapter.closes == 1
    finally:
        proceed.set()
        await asyncio.gather(task, return_exceptions=True)
        await runtime.aclose()


@pytest.mark.asyncio
async def test_rearm_tool_failure_cannot_be_followed_by_policy(tmp_path):
    from vibe.core.tools.base import InvokeContext, ToolError
    from vibe.core.tools.builtins.robo import (
        RoboDevices,
        RoboDevicesArgs,
        RoboDevicesConfig,
        RoboRunPolicy,
        RoboRunPolicyArgs,
        RoboRunPolicyConfig,
    )

    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    context = InvokeContext(
        tool_call_id="test", session_id="test", hardware_runtime=runtime
    )
    device_tool = RoboDevices.from_config(lambda: RoboDevicesConfig())
    policy_tool = RoboRunPolicy.from_config(lambda: RoboRunPolicyConfig(), cwd=tmp_path)
    try:
        adapter.arm_fault = "error"
        with pytest.raises(ToolError):
            async for _ in device_tool.run(
                RoboDevicesArgs(
                    action="arm", device_id="sim-arm-1", lease_id=lease.lease_id
                ),
                context,
            ):
                pass
        with pytest.raises(ToolError):
            async for _ in policy_tool.run(
                RoboRunPolicyArgs(
                    device_id="sim-arm-1", lease_id=lease.lease_id, code='act("home")'
                ),
                context,
            ):
                pass
        assert adapter.actions == 0
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
async def test_user_arm_cancellation_remains_bounded_with_unresponsive_stop(
    monkeypatch,
):
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    entered = asyncio.Event()

    async def blocked_arm(device_id):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(adapter, "arm", blocked_arm)
    adapter.stop_fault = "timeout"
    task = asyncio.create_task(
        runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
    )
    try:
        await entered.wait()
        task.cancel()
        done, _ = await asyncio.wait({task}, timeout=0.5)
        assert task in done
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(HardwareRuntimeError):
            await runtime.execute(
                HardwareCommand(
                    device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
                ),
                run_id="test",
            )
        assert adapter.actions == 0
    finally:
        adapter.stop_fault = None
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await runtime.aclose()


@pytest.mark.asyncio
async def test_rejected_arm_does_not_revoke_another_valid_lease():
    adapter = LifecycleAdapter()
    runtime, lease = await ready(adapter)
    try:
        with pytest.raises(HardwareRuntimeError):
            await runtime.arm("sim-arm-1", lease_id="not-the-owner", run_id="test")
        assert adapter.stops == 0
        await runtime.execute(
            HardwareCommand(
                device_id="sim-arm-1", lease_id=lease.lease_id, action="home"
            ),
            run_id="test",
        )
        assert adapter.actions == 1
    finally:
        await runtime.aclose()
