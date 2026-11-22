from __future__ import annotations

import asyncio
from contextlib import suppress
import json
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from tests.conftest import build_test_agent_loop, build_test_vibe_config
from tests.mock.utils import mock_llm_chunk
from tests.stubs.fake_backend import FakeBackend
from vibe.core.agents.models import BuiltinAgentName
from vibe.core.hardware import DeterministicSimulatorAdapter, HardwareRuntime
from vibe.core.tools.base import InvokeContext
from vibe.core.tools.builtins.robo import (
    RoboDevices,
    RoboStop,
    RoboStopArgs,
    RoboStopConfig,
    RoboStopResult,
)
from vibe.core.types import (
    ApprovalRequestEvent,
    ApprovalResponse,
    FunctionCall,
    ToolCall,
    ToolResultEvent,
)


class YieldingAdapter(DeterministicSimulatorAdapter):
    async def connect(self, device_id):
        await asyncio.sleep(0.1)
        return await super().connect(device_id)


def device_call(action, index, **kwargs):
    return ToolCall(
        id=f"init-{index}",
        index=index,
        function=FunctionCall(
            name="robo_devices",
            arguments=json.dumps({
                "action": action,
                "device_id": "sim-arm-1",
                **kwargs,
            }),
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "actions",
    [("connect", "acquire"), ("acquire", "connect"), ("connect", "connect", "acquire")],
)
async def test_same_batch_acquire_waits_for_connect(tmp_path, actions):
    backend = FakeBackend([
        [
            mock_llm_chunk(
                tool_calls=[device_call(action, i) for i, action in enumerate(actions)]
            )
        ],
        [mock_llm_chunk(content="Initialized")],
    ])
    agent = build_test_agent_loop(
        config=build_test_vibe_config(enabled_tools=["robo_devices"]),
        backend=backend,
        agent_name=BuiltinAgentName.AUTO_APPROVE,
    )
    await agent.hardware_runtime.aclose()
    agent.hardware_runtime = HardwareRuntime(
        adapters=[YieldingAdapter()], trace_dir=tmp_path
    )
    try:
        events = [e async for e in agent.act("Connect and acquire the robot")]
        results = [e for e in events if isinstance(e, ToolResultEvent)]
        assert len(results) == len(actions)
        assert [e.error for e in results] == [None] * len(actions)
    finally:
        await agent.aclose()


async def init_agent(tmp_path, calls, adapter, *, auto_approve=True):
    agent = build_test_agent_loop(
        config=build_test_vibe_config(
            enabled_tools=["robo_devices", "robo_stop", "todo"]
        ),
        backend=FakeBackend([
            [mock_llm_chunk(tool_calls=calls)],
            [mock_llm_chunk(content="Done")],
        ]),
        agent_name=BuiltinAgentName.AUTO_APPROVE
        if auto_approve
        else BuiltinAgentName.ASK,
    )
    await agent.hardware_runtime.aclose()
    agent.hardware_runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    return agent


async def collect(agent):
    return [
        e
        async for e in agent.act("Initialize the robot")
        if isinstance(e, ToolResultEvent)
    ]


@pytest.mark.asyncio
async def test_arm_follows_acquire_and_preserves_lease_validation(
    tmp_path, monkeypatch
):
    lease_id = UUID(int=1).hex
    monkeypatch.setattr("vibe.core.hardware.models.uuid4", lambda: UUID(int=1))
    agent = await init_agent(
        tmp_path,
        [
            device_call("arm", 0, lease_id=lease_id),
            device_call("acquire", 1),
            device_call("connect", 2),
        ],
        YieldingAdapter(),
    )
    try:
        results = await collect(agent)
        assert [r.tool_call_id for r in results] == ["init-2", "init-1", "init-0"]
        assert all(r.error is None for r in results)
        assert results[-1].result is not None
        assert results[-1].result.model_dump()["snapshot"]["status"] == "armed"
    finally:
        await agent.aclose()


class FailingAdapter(YieldingAdapter):
    async def connect(self, device_id):
        raise RuntimeError("connection deliberately failed")


@pytest.mark.asyncio
async def test_connect_failure_blocks_acquire_and_arm_before_runtime(
    tmp_path, monkeypatch
):
    agent = await init_agent(
        tmp_path,
        [
            device_call("connect", 0),
            device_call("acquire", 1),
            device_call("arm", 2, lease_id="untrusted"),
        ],
        FailingAdapter(),
    )
    acquire = AsyncMock(wraps=agent.hardware_runtime.acquire_lease)
    arm = AsyncMock(wraps=agent.hardware_runtime.arm)
    monkeypatch.setattr(agent.hardware_runtime, "acquire_lease", acquire)
    monkeypatch.setattr(agent.hardware_runtime, "arm", arm)
    try:
        results = await collect(agent)
        assert "adapter_error" in (results[0].error or "")
        assert all("dependency_failed" in (r.error or "") for r in results[1:])
        acquire.assert_not_awaited()
        arm.assert_not_awaited()
        assert agent.stats.tool_calls_failed == len(results)
        assert len([m for m in agent.messages if m.role == "tool"]) == len(results)
    finally:
        await agent.aclose()


@pytest.mark.asyncio
async def test_acquire_failure_blocks_arm_without_substituting_lease(
    tmp_path, monkeypatch
):
    agent = await init_agent(
        tmp_path,
        [device_call("acquire", 0), device_call("arm", 1, lease_id="invented")],
        YieldingAdapter(),
    )
    await agent.hardware_runtime.connect("sim-arm-1", run_id="setup")
    lease = await agent.hardware_runtime.acquire_lease(
        "sim-arm-1", owner="operator", run_id="setup"
    )
    arm = AsyncMock(wraps=agent.hardware_runtime.arm)
    monkeypatch.setattr(agent.hardware_runtime, "arm", arm)
    try:
        results = await collect(agent)
        assert "lease_conflict" in (results[0].error or "")
        assert "dependency_failed" in (results[1].error or "")
        arm.assert_not_awaited()
        assert lease.lease_id != "invented"
    finally:
        await agent.aclose()


class GatedAdapter(DeterministicSimulatorAdapter):
    def __init__(self):
        super().__init__()
        self.started = asyncio.Event()
        self.proceed = asyncio.Event()
        self.stop_started = asyncio.Event()

    async def connect(self, device_id):
        self.started.set()
        await self.proceed.wait()
        return await super().connect(device_id)

    async def stop(self, device_id, reason):
        self.stop_started.set()
        return await super().stop(device_id, reason)


@pytest.mark.asyncio
async def test_cancel_connect_never_dispatches_queued_acquire_or_arm(
    tmp_path, monkeypatch
):
    adapter = GatedAdapter()
    agent = await init_agent(
        tmp_path,
        [
            device_call("connect", 0),
            device_call("acquire", 1),
            device_call("arm", 2, lease_id="unused"),
        ],
        adapter,
    )
    acquire = AsyncMock(wraps=agent.hardware_runtime.acquire_lease)
    arm = AsyncMock(wraps=agent.hardware_runtime.arm)
    monkeypatch.setattr(agent.hardware_runtime, "acquire_lease", acquire)
    monkeypatch.setattr(agent.hardware_runtime, "arm", arm)
    task = asyncio.create_task(collect(agent))
    try:
        async with asyncio.timeout(2):
            await adapter.started.wait()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        acquire.assert_not_awaited()
        arm.assert_not_awaited()
        assert not agent.hardware_runtime.connected_device_ids
    finally:
        adapter.proceed.set()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await agent.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("ordered", [True, False])
@pytest.mark.parametrize("stop_style", ["runtime", "tool", "global"])
async def test_other_tools_and_stop_reach_adapter_during_connect(
    tmp_path, monkeypatch, ordered, stop_style
):
    if not ordered:
        monkeypatch.setattr(
            RoboDevices, "batch_order", classmethod(lambda cls, args: None)
        )
    adapter = GatedAdapter()
    calls = [
        device_call("connect", 0),
        device_call("acquire", 1),
        ToolCall(
            id="todo",
            index=2,
            function=FunctionCall(name="todo", arguments='{"action":"read"}'),
        ),
    ]
    agent = await init_agent(tmp_path, calls, adapter)
    todo_done = asyncio.Event()
    results = []

    async def run():
        async for e in agent.act("Initialize and read todos"):
            if isinstance(e, ToolResultEvent):
                results.append(e)
                if e.tool_call_id == "todo":
                    todo_done.set()

    async def request_stop():
        if stop_style == "global":
            report = await agent.hardware_runtime.stop_all(
                reason="operator stop", run_id="test"
            )
            assert report.all_acknowledged
            return report.receipts[0]
        if stop_style == "tool":
            tool = RoboStop.from_config(lambda: RoboStopConfig())
            items = [
                item
                async for item in tool.run(
                    RoboStopArgs(
                        device_id="sim-arm-1", reason="operator stop", run_id="test"
                    ),
                    InvokeContext(
                        tool_call_id="stop-test",
                        hardware_runtime=agent.hardware_runtime,
                    ),
                )
                if isinstance(item, RoboStopResult)
            ]
            return items[0].receipt
        return await agent.hardware_runtime.stop(
            "sim-arm-1", reason="operator stop", run_id="test"
        )

    task = asyncio.create_task(run())
    try:
        async with asyncio.timeout(2):
            await adapter.started.wait()
            await todo_done.wait()
            stopping = asyncio.create_task(request_stop())
            await adapter.stop_started.wait()
            assert not adapter.proceed.is_set()
            adapter.proceed.set()
            receipt = await stopping
            assert receipt.acknowledged
            await task
        assert not any(r.tool_call_id == "init-1" and r.error is None for r in results)
        assert not agent.hardware_runtime.connected_device_ids
    finally:
        adapter.proceed.set()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await agent.aclose()


@pytest.mark.asyncio
async def test_arming_denial_blocks_later_arm_and_keeps_permissions(
    tmp_path, monkeypatch
):
    lease_id = UUID(int=1).hex
    monkeypatch.setattr("vibe.core.hardware.models.uuid4", lambda: UUID(int=1))
    calls = [
        device_call("connect", 0),
        device_call("acquire", 1),
        device_call("arm", 2, lease_id=lease_id),
        device_call("arm", 3, lease_id=lease_id),
    ]
    agent = await init_agent(tmp_path, calls, YieldingAdapter(), auto_approve=False)
    arm = AsyncMock(wraps=agent.hardware_runtime.arm)
    monkeypatch.setattr(agent.hardware_runtime, "arm", arm)
    results = []
    approvals = []
    try:
        async for event in agent.act("Initialize the robot"):
            if isinstance(event, ApprovalRequestEvent):
                approvals.append(event.tool_call_id)
                agent.resolve_approval_request(
                    event.request_id, ApprovalResponse.NO, None
                )
            if isinstance(event, ToolResultEvent):
                results.append(event)
        assert approvals == ["init-2"]
        assert results[2].skipped
        assert "dependency_failed" in (results[3].error or "")
        arm.assert_not_awaited()
    finally:
        await agent.aclose()


@pytest.mark.asyncio
async def test_different_devices_connect_concurrently(tmp_path, monkeypatch):
    adapter = DeterministicSimulatorAdapter()
    snapshot = await adapter.connect("sim-arm-1")
    agent = await init_agent(
        tmp_path,
        [device_call("connect", 0), device_call("connect", 1, device_id="other-arm")],
        adapter,
    )
    started = {"sim-arm-1": asyncio.Event(), "other-arm": asyncio.Event()}
    proceed = asyncio.Event()

    async def connect(device_id, *, run_id):
        started[device_id].set()
        await proceed.wait()
        return snapshot.model_copy(update={"device_id": device_id})

    monkeypatch.setattr(agent.hardware_runtime, "connect", connect)
    task = asyncio.create_task(collect(agent))
    try:
        async with asyncio.timeout(2):
            await started["sim-arm-1"].wait()
            await started["other-arm"].wait()
            proceed.set()
            results = await task
        assert all(r.error is None for r in results)
    finally:
        proceed.set()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await agent.aclose()


@pytest.mark.asyncio
async def test_failed_dependency_does_not_poison_next_batch_after_confirmed_stop(
    tmp_path,
):
    class OnceFailingAdapter(YieldingAdapter):
        calls = 0

        async def connect(self, device_id):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("first connect fails")
            return await super().connect(device_id)

    first = [device_call("connect", 0), device_call("acquire", 1)]
    second = [device_call("connect", 2), device_call("acquire", 3)]
    agent = await init_agent(tmp_path, first, OnceFailingAdapter())
    agent.backend = FakeBackend([
        [mock_llm_chunk(tool_calls=first)],
        [
            mock_llm_chunk(
                tool_calls=[
                    ToolCall(
                        id="confirm-stop",
                        index=0,
                        function=FunctionCall(
                            name="robo_stop",
                            arguments=json.dumps({
                                "device_id": "sim-arm-1",
                                "reason": "confirm failed connection stopped",
                            }),
                        ),
                    )
                ]
            )
        ],
        [mock_llm_chunk(tool_calls=second)],
        [mock_llm_chunk(content="Done")],
    ])
    try:
        results = await collect(agent)
        assert "dependency_failed" in (results[1].error or "")
        assert [r.error for r in results[2:]] == [None, None, None]
    finally:
        await agent.aclose()
