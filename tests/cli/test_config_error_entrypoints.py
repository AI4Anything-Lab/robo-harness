from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from pydantic import BaseModel, ValidationError, field_validator
import pytest

from vibe.cli.config_errors import format_config_error


def test_validation_formatter_does_not_echo_custom_validator_messages():
    class Settings(BaseModel):
        name: str

        @field_validator("name")
        @classmethod
        def reject_name(cls, value: str) -> str:
            raise ValueError(f"Invalid private input: {value}")

    with pytest.raises(ValidationError) as exc:
        Settings(name="SYNTHETIC_PRIVATE_FIELD")
    formatted = format_config_error(exc.value)
    assert "name:" in formatted
    assert "SYNTHETIC_PRIVATE_FIELD" not in formatted
    assert "Invalid private input" not in formatted


def test_mcp_argument_validation_does_not_echo_invalid_auth_value(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "config.toml").write_text("enable_telemetry=false\n")
    result = subprocess.run(
        [
            str(Path(sys.executable).with_name("robo")),
            "mcp",
            "add",
            "example",
            "--url",
            "http://127.0.0.1:1",
            "--api-key-env",
            "SYNTHETIC_PRIVATE_FIELD invalid",
        ],
        cwd=tmp_path,
        env={**os.environ, "VIBE_HOME": str(profile)},
        capture_output=True,
        text=True,
        timeout=10,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 2
    assert "api_key_env" in output
    assert "SYNTHETIC_PRIVATE_FIELD" not in output
    assert "Traceback" not in output


@pytest.mark.parametrize("args", [["--setup"], ["mcp", "remove", "absent"]])
def test_config_storage_error_is_reported_without_traceback(tmp_path, args):
    profile = tmp_path / "profile"
    (profile / "config.toml").mkdir(parents=True)
    result = subprocess.run(
        [str(Path(sys.executable).with_name("robo")), *args],
        env={**os.environ, "VIBE_HOME": str(profile)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=10,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Cannot read" in output
    assert "VIBE_HOME" in output
    assert "Traceback" not in output


@pytest.mark.parametrize(
    "args",
    [
        ["--legacy-harness", "-p", "offline"],
        ["--setup"],
        ["mcp", "remove", "absent"],
        ["mcp", "add", "local", "--transport", "stdio", "--command", "false"],
    ],
)
@pytest.mark.parametrize(
    "contents, expected",
    [
        (
            '["SYNTHETIC_PRIVATE_FIELD"]\nx=1\n["SYNTHETIC_PRIVATE_FIELD"]\ny=2\n',
            "Invalid TOML",
        ),
        ('api_timeout="SYNTHETIC_PRIVATE_FIELD"\n', "api_timeout"),
        ("[[models]]\nname=32\n", "models"),
        ('[[models]]\nname="SYNTHETIC_PRIVATE_FIELD"\nprovider=42\n', "provider"),
        ('[[models]]\nprovider="SYNTHETIC_PRIVATE_FIELD"\n', "models"),
    ],
)
def test_config_errors_are_safe_at_every_cli_entrypoint(
    tmp_path, args, contents, expected
):
    profile = tmp_path / "profile [red]"
    profile.mkdir()
    config = profile / "config.toml"
    config.write_text(contents)
    env = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "HOME", "TMPDIR", "LANG"}
    }
    env.update(VIBE_HOME=str(profile), VIBE_ENABLE_TELEMETRY="false")
    result = subprocess.run(
        [str(Path(sys.executable).with_name("robo")), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Traceback" not in output
    assert "SYNTHETIC_PRIVATE_FIELD" not in output
    assert "input_value" not in output
    assert "LayerImplementationError" not in output
    assert expected in output
    if "models" == expected:
        assert str(config) in output
        assert "alias" in output and "name" in output
    assert config.read_text() == contents
