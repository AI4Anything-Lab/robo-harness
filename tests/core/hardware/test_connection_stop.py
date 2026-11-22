from __future__ import annotations

import asyncio
from contextlib import suppress

import pytest

from vibe.core.hardware import (
    DeterministicSimulatorAdapter,
    HardwareRuntime,
    HardwareRuntimeError,
)


class GatedConnectAdapter(DeterministicSimulatorAdapter):
    def __init__(self, mode="confirmed"):
        super().__init__()
        self.mode = mode
        self.started = asyncio.Event()
        self.finish = asyncio.Event()
        self.first_stop = asyncio.Event()
        self.confirming = asyncio.Event()
        self.confirm = asyncio.Event()
        self.confirm.set()
        self.stop_reasons = []

    async def connect(self, device_id):
        self.started.set()
        await self.finish.wait()
        if self.mode == "connect_failure":
            raise RuntimeError("connect failed")
        return await super().connect(device_id)

    async def stop(self, device_id, reason):
        self.stop_reasons.append(reason)
        receipt = await super().stop(device_id, reason)
        if reason == "connect interrupted by stop":
            self.confirming.set()
            await self.confirm.wait()
            if self.mode == "negative_ack":
                return receipt.model_copy(update={"acknowledged": False})
            if self.mode == "wrong_device":
                return receipt.model_copy(update={"device_id": "other-device"})
            if self.mode == "adapter_error":
                raise RuntimeError("confirmation failed")
        else:
            self.first_stop.set()
        return receipt


async def close_tasks(runtime, adapter, *tasks):
    adapter.finish.set()
    adapter.confirm.set()
    for task in tasks:
        if not task.done():
            task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError, HardwareRuntimeError):
            await task
    await runtime.aclose()


@pytest.mark.asyncio
async def test_stop_uses_connection_confirmation_while_outer_caller_keeps_running():
    adapter = GatedConnectAdapter()
    runtime = HardwareRuntime(adapters=[adapter])
    release_caller = asyncio.Event()
    errors = []

    async def caller():
        try:
            await runtime.connect("sim-arm-1", run_id="connect")
        except HardwareRuntimeError as error:
            errors.append(error.code)
        await release_caller.wait()

    connecting = asyncio.create_task(caller())
    await adapter.started.wait()
    stopping = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="stop")
    )
    try:
        await adapter.first_stop.wait()
        adapter.finish.set()
        async with asyncio.timeout(1):
            receipt = await stopping
        assert receipt.acknowledged
        assert errors == ["stopped_before_start"]
        assert not connecting.done()
        assert adapter.stop_reasons == ["operator", "connect interrupted by stop"]
        assert not runtime.connected_device_ids
        assert runtime.read_trace("stop").events[-1].kind == "stop_acknowledged"
    finally:
        release_caller.set()
        await close_tasks(runtime, adapter, connecting, stopping)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["confirmed", "negative_ack", "wrong_device", "adapter_error"]
)
async def test_stop_after_adapter_opens_but_before_connect_returns(monkeypatch, mode):
    adapter = GatedConnectAdapter(mode)
    adapter.finish.set()
    runtime = HardwareRuntime(adapters=[adapter])
    recording = asyncio.Event()
    finish_record = asyncio.Event()
    original_record = runtime._record

    async def record(run_id, kind, **kwargs):
        if kind == "device_connected":
            recording.set()
            await finish_record.wait()
        await original_record(run_id, kind, **kwargs)

    monkeypatch.setattr(runtime, "_record", record)
    connecting = asyncio.create_task(runtime.connect("sim-arm-1", run_id="connect"))
    await recording.wait()
    stopping = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="stop")
    )
    try:
        await adapter.first_stop.wait()
        finish_record.set()
        async with asyncio.timeout(1):
            if mode == "confirmed":
                assert (await stopping).acknowledged
            else:
                with pytest.raises(HardwareRuntimeError) as stop_error:
                    await stopping
                assert stop_error.value.code == "stop_unconfirmed"
                assert not runtime.connected_device_ids
            with pytest.raises(HardwareRuntimeError) as error:
                await connecting
        if mode == "confirmed":
            assert error.value.code == "stopped_before_start"
        else:
            assert not any(
                e.kind == "stop_acknowledged" for e in runtime.read_trace("stop").events
            )
        assert adapter.stop_reasons == ["operator", "connect interrupted by stop"]
    finally:
        finish_record.set()
        await close_tasks(runtime, adapter, connecting, stopping)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["negative_ack", "wrong_device", "adapter_error", "connect_failure"]
)
async def test_failed_confirmation_stays_failed_when_outer_caller_swallows_error(mode):
    adapter = GatedConnectAdapter(mode)
    runtime = HardwareRuntime(adapters=[adapter])

    async def caller():
        with suppress(HardwareRuntimeError):
            await runtime.connect("sim-arm-1", run_id="connect")

    connecting = asyncio.create_task(caller())
    await adapter.started.wait()
    stopping = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="stop")
    )
    try:
        await adapter.first_stop.wait()
        adapter.finish.set()
        async with asyncio.timeout(1):
            with pytest.raises(HardwareRuntimeError) as error:
                await stopping
            await connecting
        assert error.value.code == "stop_unconfirmed"
        assert not runtime.connected_device_ids
        assert not any(
            e.kind == "stop_acknowledged" for e in runtime.read_trace("stop").events
        )
    finally:
        await close_tasks(runtime, adapter, connecting, stopping)


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_stage", ["connecting", "confirming"])
async def test_cancelled_connection_never_counts_as_confirmed_stop(cancel_stage):
    adapter = GatedConnectAdapter()
    adapter.confirm.clear()
    runtime = HardwareRuntime(adapters=[adapter])
    connecting = asyncio.create_task(runtime.connect("sim-arm-1", run_id="connect"))
    await adapter.started.wait()
    stopping = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="operator", run_id="stop")
    )
    try:
        await adapter.first_stop.wait()
        if cancel_stage == "confirming":
            adapter.finish.set()
            await adapter.confirming.wait()
        connecting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await connecting
        async with asyncio.timeout(1):
            with pytest.raises(HardwareRuntimeError) as error:
                await stopping
        assert error.value.code == "stop_unconfirmed"
    finally:
        await close_tasks(runtime, adapter, connecting, stopping)


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", ["cancel", "timeout", "none"])
async def test_interrupted_stop_waiter_does_not_poison_other_waiters(interrupt):
    adapter = GatedConnectAdapter()
    runtime = HardwareRuntime(adapters=[adapter], global_stop_timeout_seconds=0.02)
    connecting = asyncio.create_task(runtime.connect("sim-arm-1", run_id="connect"))
    await adapter.started.wait()

    async def first_stop():
        if interrupt == "timeout":
            report = await runtime.stop_all(reason="first", run_id="first")
            assert not report.all_acknowledged
            assert "sim-arm-1" in report.failures
        else:
            return await runtime.stop("sim-arm-1", reason="first", run_id="first")

    first = asyncio.create_task(first_stop())
    await adapter.first_stop.wait()
    if interrupt == "cancel":
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
    elif interrupt == "timeout":
        await first
    assert not connecting.done()
    adapter.first_stop.clear()
    second = asyncio.create_task(
        runtime.stop("sim-arm-1", reason="second", run_id="second")
    )
    try:
        await adapter.first_stop.wait()
        adapter.finish.set()
        async with asyncio.timeout(1):
            assert (await second).acknowledged
            if interrupt == "none":
                first_receipt = await first
                assert first_receipt is not None and first_receipt.acknowledged
            with pytest.raises(HardwareRuntimeError) as error:
                await connecting
        assert error.value.code == "stopped_before_start"
    finally:
        await close_tasks(runtime, adapter, connecting, first, second)
