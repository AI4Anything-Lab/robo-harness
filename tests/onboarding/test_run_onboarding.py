from __future__ import annotations

from pathlib import Path
import shlex
import sys
from typing import override

import pytest
from textual.app import App

from vibe.setup import onboarding


class StubApp(App[str | None]):
    def __init__(self, return_value: str | None) -> None:
        super().__init__()
        self._return_value = return_value

    @override
    def run(self, *args: object, **kwargs: object) -> str | None:
        return self._return_value


def _exit_raiser(code: int = 0) -> None:
    raise SystemExit(code)


def test_exits_on_cancel(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "exit", _exit_raiser)

    with pytest.raises(SystemExit) as excinfo:
        onboarding.run_onboarding(StubApp(None))

    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "Setup cancelled. See you next time!" in out


def test_warns_on_save_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "exit", _exit_raiser)

    onboarding.run_onboarding(StubApp("save_error:disk full"))

    out = capsys.readouterr().out
    assert "Could not save API key" in out
    assert "disk full" in out


def test_exits_on_invalid_api_key_env_var(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "exit", _exit_raiser)

    with pytest.raises(SystemExit) as excinfo:
        onboarding.run_onboarding(StubApp("env_var_error:BAD=NAME"))

    assert excinfo.value.code == 1
    out = capsys.readouterr().out
    assert "Could not save the API key because this provider is configured" in out
    assert "invalid" in out
    assert "environment variable name: BAD=NAME" in out
    assert "was not saved for this session" in out
    assert "set for this session only" not in out


def test_warns_on_provider_config_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "exit", _exit_raiser)

    onboarding.run_onboarding(
        StubApp("provider_config_error:failed to persist provider config")
    )

    out = capsys.readouterr().out
    assert "Could not save provider config" in out
    assert "API key was saved" in out
    assert "persisted to config.toml" in out
    assert "set for this session only" not in out


def test_successfully_completes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "exit", _exit_raiser)

    onboarding.run_onboarding(StubApp("completed"))

    out = capsys.readouterr().out
    assert "Setup complete" in out
    assert "VIBE_HOME=" in out


@pytest.mark.parametrize("experimental", [False, True])
def test_setup_command_preserves_profile_installation_and_mode(
    tmp_path, monkeypatch, capsys, experimental
):
    profile = tmp_path / "profile '[red] $literal"
    workdir = tmp_path / "workspace with spaces"
    workdir.mkdir()
    monkeypatch.setenv("VIBE_HOME", str(profile))
    monkeypatch.chdir(workdir)
    onboarding.run_onboarding(StubApp("completed"), experimental_harness=experimental)
    output = capsys.readouterr().out
    command = next(
        line for line in output.splitlines() if line.startswith("VIBE_HOME=")
    )
    words = shlex.split(command)
    assert words[0] == f"VIBE_HOME={profile}"
    assert words[1] == str(Path(sys.executable).with_name("robo"))
    assert words[words.index("--workdir") + 1] == str(workdir.resolve())
    assert ("--experimental-harness" in words) is experimental
    assert "--auto-approve" not in words
