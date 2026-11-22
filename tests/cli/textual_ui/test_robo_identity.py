from __future__ import annotations

import pytest

from tests.conftest import build_test_vibe_app
from vibe.cli.textual_ui.notifications.adapters.textual_notification_adapter import (
    TextualNotificationAdapter,
)
from vibe.cli.textual_ui.widgets.messages import InterruptMessage
from vibe.cli.textual_ui.widgets.no_markup_static import NoMarkupStatic


@pytest.mark.asyncio
async def test_app_title_and_interrupt_message_use_robo_after_clear():
    app = build_test_vibe_app()
    async with app.run_test() as pilot:
        notifier = app._terminal_notifier
        assert isinstance(notifier, TextualNotificationAdapter)
        assert notifier._default_title == "Robo"
        notifier.set_default_title("Temporary session")
        notifier.set_default_title("")
        assert notifier._default_title == "Robo"
        await app.mount(InterruptMessage())
        await pilot.pause()
        widget = app.query_one(".interrupt-content", NoMarkupStatic)
        assert str(widget.content) == "Interrupted · What should Robo do instead?"
