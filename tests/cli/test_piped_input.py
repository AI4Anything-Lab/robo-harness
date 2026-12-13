from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.e2e.common import write_e2e_config
from tests.e2e.mock_server import StreamingMockServer


@pytest.mark.parametrize("args", [[], ["-p"], ["-p", "explicit"]])
def test_actual_pipe_without_key_fails_without_onboarding(tmp_path, args):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "config.toml").write_text("enable_telemetry=false\n")
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
    env.update(
        HOME=str(tmp_path), VIBE_HOME=str(profile), VIBE_TEST_DISABLE_KEYRING="1"
    )
    result = subprocess.run(
        [str(Path(sys.executable).with_name("robo")), "--legacy-harness", *args],
        cwd=tmp_path,
        env=env,
        input="from pipe",
        text=True,
        capture_output=True,
        timeout=3,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1
    assert "Missing" in output and "--setup" in output
    assert "Let's get you started" not in output
    assert "\x1b[?1049h" not in output


@pytest.mark.parametrize(
    "args, expected", [([], "from pipe"), (["-p", "explicit"], "explicit")]
)
def test_actual_pipe_completes_against_configured_backend(tmp_path, args, expected):
    server = StreamingMockServer()
    server.start()
    try:
        profile = tmp_path / "profile"
        write_e2e_config(profile, server.api_base)
        env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
        env.update(
            HOME=str(tmp_path),
            VIBE_HOME=str(profile),
            VIBE_TEST_DISABLE_KEYRING="1",
            VIBE_TEST_DISABLE_AUTO_TITLE="1",
            VIBE_ENABLE_TELEMETRY="false",
            VIBE_E2E_API_KEY="fake-key",
        )
        result = subprocess.run(
            [str(Path(sys.executable).with_name("robo")), "--legacy-harness", *args],
            cwd=tmp_path,
            env=env,
            input="from pipe",
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert result.returncode == 0, result.stderr
        assert "Hello from mock server" in result.stdout
        assert "\x1b[?1049h" not in result.stdout
        assert len(server.requests) == 1
        user_messages = [
            message.get("content")
            for message in server.requests[0].get("messages", [])
            if message.get("role") == "user"
        ]
        assert user_messages == [expected]
    finally:
        server.stop()


@pytest.mark.parametrize("command", ["robo", "robo-acp"])
def test_setup_with_closed_stdin_exits_before_starting_ui(tmp_path, command):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "config.toml").write_text("enable_telemetry=false\n")
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
    env.update(
        HOME=str(tmp_path), VIBE_HOME=str(profile), VIBE_TEST_DISABLE_KEYRING="1"
    )
    result = subprocess.run(
        [str(Path(sys.executable).with_name(command)), "--setup"],
        cwd=tmp_path,
        env=env,
        input="",
        text=True,
        capture_output=True,
        timeout=5,
    )
    assert result.returncode == 1
    assert "interactive terminal" in result.stderr
    assert "\x1b[?1049h" not in result.stderr
