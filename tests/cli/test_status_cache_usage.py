from __future__ import annotations

import pytest

from tests.conftest import build_test_vibe_app
from vibe.cli.textual_ui.widgets.messages import UserCommandMessage


@pytest.mark.asyncio
@pytest.mark.parametrize("reported", [False, True])
async def test_status_distinguishes_unknown_from_zero(reported):
    app = build_test_vibe_app()
    async with app.run_test() as pilot:
        stats = app.app_server.resources.runtime.stats
        stats.session_cached_tokens_reported = reported
        stats.last_turn_cached_tokens_reported = reported
        await app._show_status()
        await pilot.pause()
        content = app.query(UserCommandMessage).last()._content
    if reported:
        assert "including 0 cached" in content
        assert "cache usage unknown" not in content
    else:
        assert "cache usage unknown" in content
        assert "including 0 cached" not in content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rate, expected",
    [
        (None, "Unknown (pricing not configured)"),
        (0, "$0.0000 (estimate"),
        (2, "$2.0020 (estimate"),
    ],
)
async def test_status_distinguishes_unknown_price_from_explicit_zero(rate, expected):
    app = build_test_vibe_app()
    async with app.run_test() as pilot:
        stats = app.app_server.resources.runtime.stats
        stats.input_price_per_million = rate
        stats.output_price_per_million = rate
        stats.session_prompt_tokens = 1000000
        stats.session_completion_tokens = 1000
        await app._show_status()
        await pilot.pause()
        content = app.query(UserCommandMessage).last()._content
    assert expected in content
    if rate is None:
        assert "$0.0000" not in content
