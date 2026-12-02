from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from tests.conftest import build_test_agent_loop
from tests.core.agent_loop.test_request_retry import (
    MIXED_CHANNEL_MESSAGE,
    FaultBackend,
    gateway_error,
)
from tests.mock.utils import mock_llm_chunk
from vibe.core.agents.models import BuiltinAgentName
from vibe.core.config.models import GenerationConfig
from vibe.core.hardware.models import GlobalStopReport
from vibe.core.types import FunctionCall, Role, ToolCall


async def hardware_agent(build_config, *, streaming=True, fail_on=None):
    backend = FaultBackend(
        fail_on or {2}, error=gateway_error(400, message=MIXED_CHANNEL_MESSAGE)
    )
    agent = build_test_agent_loop(
        config=build_config(
            enabled_tools=["robo_run_policy", "robo_observe"],
            generation=GenerationConfig(enabled=True, enforce_limits=False),
        ),
        backend=backend,
        agent_name=BuiltinAgentName.AUTO_APPROVE,
        enable_streaming=streaming,
    )
    runtime = agent.hardware_runtime
    await runtime.connect("sim-arm-1", run_id="retry-test")
    lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="retry-test")
    await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="retry-test")
    backend._streams = [
        [
            mock_llm_chunk(
                tool_calls=[
                    ToolCall(
                        id="move-once",
                        index=0,
                        function=FunctionCall(
                            name="robo_run_policy",
                            arguments=json.dumps({
                                "device_id": "sim-arm-1",
                                "lease_id": lease.lease_id,
                                "run_id": "retry-test",
                                "code": "home()",
                            }),
                        ),
                    )
                ],
                stop_reason="tool_calls",
            )
        ],
        [
            mock_llm_chunk(
                content="I will inspect and acquire a new lease before continuing."
            )
        ],
    ]
    return agent, backend


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_retry_pauses_once_refreshes_state_and_never_replays(
    build_config, monkeypatch, streaming
):
    agent, backend = await hardware_agent(
        build_config, streaming=streaming, fail_on={2, 3}
    )
    monkeypatch.setattr(
        "vibe.core.agent_loop._request_retry.retry_delay", lambda *args: 0
    )
    runtime = agent.hardware_runtime
    stop = AsyncMock(wraps=runtime.stop_all)
    observe = AsyncMock(wraps=runtime.recovery_observation)
    monkeypatch.setattr(runtime, "stop_all", stop)
    monkeypatch.setattr(runtime, "recovery_observation", observe)
    notices = []

    async def notice(reason):
        # Must already be stopped before the backoff starts.
        assert not runtime._armed
        assert not runtime._leases
        notices.append(reason)

    agent.notice_retry = notice
    [_ async for _ in agent.act("Do one action, then continue from current state")]
    assert backend.attempts == 4
    assert runtime._task_actions == 1
    assert len(notices) == 2
    stop.assert_awaited_once()
    assert observe.await_count == 2
    retry_notes = [
        m
        for m in backend.requests_messages[-1]
        if m.role == Role.user
        and m.injected
        and "model request failed" in (m.content or "")
    ]
    assert len(retry_notes) == 1
    content = retry_notes[0].content
    assert content is not None
    assert "leases were revoked" in content
    assert "Do not replay" in content
    assert '"sim-arm-1"' in content
    assert any(m.role == Role.tool for m in backend.requests_messages[-1])


@pytest.mark.asyncio
async def test_cancel_during_hardware_retry_keeps_stop_and_releases(build_config):
    agent, backend = await hardware_agent(build_config)
    entered = asyncio.Event()

    async def notice(reason):
        assert not agent.hardware_runtime._armed
        entered.set()

    agent.notice_retry = notice

    async def run():
        return [_ async for _ in agent.act("Continue")]

    task = asyncio.create_task(run())
    try:
        await asyncio.wait_for(entered.wait(), 3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert backend.attempts == 2
        assert agent.hardware_runtime._task_actions == 1
        assert not agent.hardware_runtime._leases
        assert not agent.hardware_runtime._armed
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_unconfirmed_stop_prevents_another_model_request(
    build_config, monkeypatch
):
    agent, backend = await hardware_agent(build_config)
    monkeypatch.setattr(
        agent.hardware_runtime,
        "stop_all",
        AsyncMock(return_value=GlobalStopReport(failures={"sim-arm-1": "no ACK"})),
    )
    with pytest.raises(RuntimeError, match="stop was not confirmed"):
        [_ async for _ in agent.act("Continue")]
    assert backend.attempts == 2
    assert agent.hardware_runtime._task_actions == 1


@pytest.mark.asyncio
async def test_failed_fresh_observation_does_not_resume_from_old_state(
    build_config, monkeypatch
):
    agent, backend = await hardware_agent(build_config)
    monkeypatch.setattr(
        "vibe.core.agent_loop._request_retry.retry_delay", lambda *args: 0
    )
    monkeypatch.setattr(
        agent.hardware_runtime,
        "recovery_observation",
        AsyncMock(side_effect=RuntimeError("sensor unavailable")),
    )
    with pytest.raises(RuntimeError, match="sensor unavailable"):
        [_ async for _ in agent.act("Continue")]
    assert backend.attempts == 2
    assert agent.hardware_runtime._task_actions == 1
    assert not agent.hardware_runtime._armed


@pytest.mark.asyncio
async def test_continuous_mixed_channel_retry_keeps_existing_no_task_cap(
    build_config, monkeypatch
):
    agent, backend = await hardware_agent(build_config, fail_on={2, 3, 4, 5})
    agent.config.generation.max_calls = 1
    monkeypatch.setattr(
        "vibe.core.agent_loop._request_retry.retry_delay", lambda *args: 0
    )
    [_ async for _ in agent.act("Continue")]
    assert backend.attempts == agent.generation.calls == 6
    assert agent.hardware_runtime._task_actions == 1
