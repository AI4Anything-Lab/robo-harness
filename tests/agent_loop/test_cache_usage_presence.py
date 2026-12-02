from __future__ import annotations

import json
import logging

import pytest

from tests.conftest import build_test_agent_loop
from vibe.app_server._projection import project_stats
from vibe.core.agent_loop._generation import GenerationControl
from vibe.core.config.models import GenerationConfig
from vibe.core.types import AgentStats, LLMChunk, LLMMessage, LLMUsage, Role
from vibe.observability.logging import log_model_call_success


@pytest.mark.parametrize("unknown_first", [False, True])
def test_session_mixed_usage_remains_unknown_and_survives_persistence(unknown_first):
    agent = build_test_agent_loop()
    known = LLMUsage(prompt_tokens=100, cached_tokens=30, cached_tokens_reported=True)
    unknown = LLMUsage(prompt_tokens=200)
    first, second = (unknown, known) if unknown_first else (known, unknown)
    agent._update_stats(first, 1)
    assert agent.stats.session_cached_tokens_reported is first.cached_tokens_reported
    agent._update_stats(second, 1)
    assert agent.stats.session_cached_tokens == 30
    assert not agent.stats.session_cached_tokens_reported
    assert agent.stats.last_turn_cached_tokens_reported is second.cached_tokens_reported
    snapshot = project_stats(agent)
    assert not snapshot.session_cached_tokens_reported
    assert snapshot.last_turn_cached_tokens_reported is second.cached_tokens_reported
    restored = AgentStats.model_validate_json(agent.stats.model_dump_json())
    assert not restored.session_cached_tokens_reported
    restored.reset_context_state()
    assert not restored.last_turn_cached_tokens_reported
    assert restored.session_cached_tokens == 30


def test_old_session_does_not_become_known_when_new_request_reports_cache():
    agent = build_test_agent_loop()
    agent.stats.session_prompt_tokens = 100
    agent._update_stats(LLMUsage(prompt_tokens=200, cached_tokens_reported=True), 1)
    assert not agent.stats.session_cached_tokens_reported


def test_missing_entire_usage_remains_unknown_after_resume_and_reported_usage():
    agent = build_test_agent_loop()
    agent._update_stats(LLMUsage(), 1)
    agent.stats = AgentStats.model_validate_json(agent.stats.model_dump_json())
    agent._update_stats(LLMUsage(prompt_tokens=100, cached_tokens_reported=True), 1)
    assert not agent.stats.session_cached_tokens_reported


def test_only_reported_zeros_are_known_through_reset_and_projection():
    agent = build_test_agent_loop()
    for _ in range(2):
        agent._update_stats(LLMUsage(prompt_tokens=100, cached_tokens_reported=True), 1)
    assert project_stats(agent).session_cached_tokens_reported
    agent.stats.reset_context_state()
    assert agent.stats.session_cached_tokens_reported
    assert not agent.stats.last_turn_cached_tokens_reported


@pytest.mark.parametrize("reported", [False, True])
def test_audit_and_log_distinguish_unknown_from_zero(tmp_path, caplog, reported):
    usage = LLMUsage(prompt_tokens=100, cached_tokens_reported=reported)
    control = GenerationControl(
        GenerationConfig(enabled=True, enforce_limits=False, audit_dir=str(tmp_path))
    )
    control.finish(
        LLMChunk(message=LLMMessage(role=Role.assistant), usage=usage), 0, None
    )
    record = json.loads((tmp_path / "generation.jsonl").read_text())
    assert record["response"]["usage"]["cached_tokens"] == 0
    assert record["response"]["usage"]["cached_tokens_reported"] is reported
    with caplog.at_level(logging.INFO, logger="vibe"):
        log_model_call_success("offline", 1, **usage.model_dump())
    expected = "cached_tokens=0 " if reported else "cached_tokens=unknown "
    assert expected in caplog.text
