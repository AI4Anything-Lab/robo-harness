from __future__ import annotations

import pytest

from vibe.app_server.models import AgentStatsSnapshot
from vibe.core.config.models import ModelConfig
from vibe.core.types import AgentStats


@pytest.mark.parametrize("stats_type", [AgentStats, AgentStatsSnapshot])
def test_unknown_pricing_survives_serialization_and_differs_from_explicit_zero(
    stats_type,
):
    stats = stats_type(session_prompt_tokens=1000000, session_completion_tokens=1000)
    assert stats.session_cost is None
    assert stats_type.model_validate_json(stats.model_dump_json()).session_cost is None
    stats.input_price_per_million = 0
    stats.output_price_per_million = 0
    assert stats.session_cost == 0
    stats.input_price_per_million = 2
    stats.output_price_per_million = 10
    assert stats.session_cost == pytest.approx(2.01)


def test_custom_model_omitted_prices_remain_unknown_after_config_roundtrip():
    model = ModelConfig(name="custom", provider="external", alias="test")
    restored = ModelConfig.model_validate_json(model.model_dump_json())
    assert restored.input_price is None
    assert restored.output_price is None
