from __future__ import annotations

from unittest.mock import patch

import pytest

from vibe.cli.update_notifier.update import do_update


@pytest.mark.asyncio
async def test_source_preview_does_not_install_or_upgrade_packages():
    with patch("asyncio.create_subprocess_shell") as spawn:
        assert await do_update() is False
    spawn.assert_not_called()
