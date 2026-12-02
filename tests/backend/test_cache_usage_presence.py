from __future__ import annotations

from types import SimpleNamespace

import pytest

from vibe.core.config import ProviderConfig
from vibe.core.llm.backend._usage import cache_usage
from vibe.core.llm.backend.anthropic import AnthropicAdapter
from vibe.core.llm.backend.generic import OpenAIAdapter
from vibe.core.llm.backend.openai_responses import OpenAIResponsesAdapter
from vibe.core.llm.backend.reasoning_adapter import ReasoningAdapter
from vibe.core.types import LLMChunk, LLMMessage, LLMUsage, Role


@pytest.mark.parametrize("style", ["openai", "reasoning", "responses", "anthropic"])
@pytest.mark.parametrize(
    ("details", "expected", "reported"),
    [
        (None, 0, False),
        (["unavailable"], 0, False),
        ("unavailable", 0, False),
        ({}, 0, False),
        ({"cached_tokens": None}, 0, False),
        ({"cached_tokens": 0}, 0, True),
        ({"cached_tokens": 60}, 60, True),
        ({"cached_tokens": "60"}, 60, True),
        ({"cached_tokens": -1}, 0, False),
        ({"cached_tokens": True}, 0, False),
        ({"cached_tokens": "invalid"}, 0, False),
    ],
)
def test_adapter_preserves_cache_reporting(style, details, expected, reported):
    provider = ProviderConfig(
        name="test", api_base="http://localhost", api_key_env_var=""
    )
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 10,
        "prompt_tokens_details": details,
    }
    if style in {"openai", "reasoning"}:
        adapter = OpenAIAdapter() if style == "openai" else ReasoningAdapter()
        chunk = adapter.parse_response({"usage": usage, "choices": []}, provider)
    elif style == "responses":
        chunk = OpenAIResponsesAdapter().parse_response(
            {
                "status": "completed",
                "output": [],
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 10,
                    "input_tokens_details": details,
                },
            },
            provider,
        )
    else:
        native_usage = {"input_tokens": 100, "output_tokens": 10}
        if isinstance(details, dict) and "cached_tokens" in details:
            native_usage["cache_read_input_tokens"] = details["cached_tokens"]
        chunk = AnthropicAdapter().parse_response(
            {"type": "message", "content": [], "usage": native_usage}, provider
        )
    assert chunk.usage is not None
    assert chunk.usage.cached_tokens == expected
    assert chunk.usage.cached_tokens_reported is reported


@pytest.mark.parametrize("value", [None, -1, False, 1.5, "1.5", "9" * 5000])
def test_invalid_sdk_extra_is_unknown(value):
    assert cache_usage(SimpleNamespace(cached_tokens=value)) == {
        "cached_tokens": 0,
        "cached_tokens_reported": False,
    }


@pytest.mark.parametrize("count", [0, 40])
def test_stream_empty_chunks_do_not_erase_reported_cache(count):
    chunks = [
        LLMUsage(),
        LLMUsage(prompt_tokens=100, cached_tokens=count, cached_tokens_reported=True),
        LLMUsage(completion_tokens=10),
        LLMUsage(),
    ]
    aggregate = LLMChunk(message=LLMMessage(role=Role.assistant))
    for usage in chunks:
        aggregate += LLMChunk(message=LLMMessage(role=Role.assistant), usage=usage)
    assert aggregate.usage is not None
    assert aggregate.usage.cached_tokens == count
    assert aggregate.usage.cached_tokens_reported


def test_mixed_input_usage_is_not_reported_as_complete():
    known = LLMUsage(prompt_tokens=100, cached_tokens=40, cached_tokens_reported=True)
    unknown = LLMUsage(prompt_tokens=200)
    for mixed in [known + unknown, unknown + known]:
        assert mixed.cached_tokens == 40
        assert not mixed.cached_tokens_reported
        assert not (mixed + LLMUsage()).cached_tokens_reported


def test_old_usage_without_presence_flag_remains_unknown():
    old = LLMUsage.model_validate({"prompt_tokens": 100, "cached_tokens": 0})
    assert not old.cached_tokens_reported
    reported_zero = LLMUsage(prompt_tokens=100, cached_tokens_reported=True)
    assert LLMUsage.model_validate_json(
        reported_zero.model_dump_json()
    ).cached_tokens_reported


@pytest.mark.parametrize("count", [None, 0, 40])
def test_anthropic_stream_start_usage_survives_output_delta(count):
    adapter = AnthropicAdapter()
    provider = ProviderConfig(
        name="test", api_base="http://localhost", api_key_env_var=""
    )
    usage = {"input_tokens": 100, "output_tokens": 0}
    if count is not None:
        usage["cache_read_input_tokens"] = count
    start = adapter.parse_response(
        {"type": "message_start", "message": {"usage": usage}}, provider
    )
    tail = adapter.parse_response(
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 10},
        },
        provider,
    )
    result = (start + tail).usage
    assert result is not None
    assert result.cached_tokens == (count or 0)
    assert result.cached_tokens_reported is (count is not None)
