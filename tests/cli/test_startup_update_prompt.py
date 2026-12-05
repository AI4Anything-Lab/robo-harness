from __future__ import annotations

from pathlib import Path
import subprocess
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import build_test_vibe_config
from vibe.cli.cli import _maybe_run_startup_update_prompt, _run_check_upgrade
from vibe.cli.update_notifier.update import do_update


def test_manual_update_prints_robo_source_guide_without_fetching(capsys):
    gateway = AsyncMock()
    _run_check_upgrade(AsyncMock(), update_notifier=gateway)
    gateway.fetch_update.assert_not_awaited()
    assert "AI4Anything-Lab/robo-harness/releases" in capsys.readouterr().out


@pytest.mark.parametrize("enabled", [True, False])
def test_old_profiles_and_update_cache_cannot_launch_upstream_prompt(enabled):
    with patch("vibe.setup.update_prompt.ask_update_prompt") as prompt:
        _maybe_run_startup_update_prompt(
            build_test_vibe_config(enable_update_checks=enabled), AsyncMock()
        )
    prompt.assert_not_called()


@pytest.mark.asyncio
async def test_legacy_update_executor_never_runs_a_package_manager():
    with patch("asyncio.create_subprocess_shell") as shell:
        assert await do_update() is False
    shell.assert_not_called()


def test_installer_only_prints_source_instructions(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts/install.sh"
    # An empty PATH prevents accidental package-manager/network invocations.
    result = subprocess.run(
        ["/bin/bash", str(script)],
        env={"PATH": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert "AI4Anything-Lab/robo-harness" in result.stdout
    assert "installed successfully" not in result.stdout
