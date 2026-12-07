from __future__ import annotations

from argparse import Namespace
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import build_test_vibe_config
from vibe.cli.cli import _maybe_run_startup_update_prompt, _run_check_upgrade
from vibe.cli.update_notifier.update import do_update


@pytest.mark.parametrize("update", [None, "update", "--check-upgrade"])
@pytest.mark.parametrize("invalid_encoding", [False, True])
def test_actual_cli_with_malformed_profile(tmp_path, update, invalid_encoding):
    profile = tmp_path / "profile [red]"
    profile.mkdir()
    path = profile / "config.toml"
    path.write_bytes(
        b'active_model = "\xff"' if invalid_encoding else b"active_model = [\n"
    )
    command = [str(Path(sys.executable).with_name("robo"))]
    command += [update] if update else ["-p", "Do not call a model"]
    command += ["--workdir", str(tmp_path)]
    result = subprocess.run(
        command,
        env={**os.environ, "VIBE_HOME": str(profile)},
        capture_output=True,
        text=True,
        timeout=15,
    )
    output = result.stdout + result.stderr
    assert "Traceback" not in output
    if update:
        assert result.returncode == 0
        assert "AI4Anything-Lab/robo-harness/releases" in output
    else:
        assert result.returncode == 1
        assert str(path) in output
        assert (
            "invalid UTF-8 at byte" if invalid_encoding else "end of document"
        ) in output
        assert "active_model =" not in output


def test_update_skips_config_loading(monkeypatch, capsys):
    from vibe.cli import cli

    monkeypatch.setattr(
        cli,
        "load_config_orchestrator_or_exit",
        lambda: pytest.fail("update must not load config"),
    )
    with pytest.raises(SystemExit) as result:
        cli.run_cli(Namespace(setup=False, check_upgrade=True))
    assert result.value.code == 0
    assert "AI4Anything-Lab/robo-harness/releases" in capsys.readouterr().out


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
