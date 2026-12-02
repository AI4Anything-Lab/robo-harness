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
