from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

BAD_CONFIGS = [
    ('api_timeout="SYNTHETIC_PRIVATE_FIELD"\n', "api_timeout"),
    ('[[models]]\nname="SYNTHETIC_PRIVATE_FIELD"\nprovider=42\n', "provider"),
    ("[[models]]\nname=32\n", "models"),
    (
        '["SYNTHETIC_PRIVATE_FIELD"]\nx=1\n["SYNTHETIC_PRIVATE_FIELD"]\nx=2\n',
        "Invalid TOML",
    ),
]


def isolated_env(tmp_path, contents):
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "config.toml").write_text("enable_telemetry=false\n" + contents)
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
    return {
        **env,
        "HOME": str(tmp_path),
        "VIBE_HOME": str(profile),
        "VIBE_TEST_DISABLE_KEYRING": "1",
    }


def assert_safe(output, field):
    assert field in output
    assert "SYNTHETIC_PRIVATE_FIELD" not in output
    assert "input_value" not in output
    assert "Traceback" not in output


@pytest.mark.parametrize("contents, field", BAD_CONFIGS)
def test_acp_setup_config_errors_are_safe(tmp_path, contents, field):
    result = subprocess.run(
        [str(Path(sys.executable).with_name("robo-acp")), "--setup"],
        cwd=tmp_path,
        env=isolated_env(tmp_path, contents),
        input="",
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 1
    assert_safe(result.stdout + result.stderr, field)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["session/new", "session/load"])
@pytest.mark.parametrize("contents, field", BAD_CONFIGS)
async def test_acp_protocol_config_errors_are_safe(tmp_path, contents, field, method):
    proc = await asyncio.create_subprocess_exec(
        str(Path(sys.executable).with_name("robo-acp")),
        "--legacy-harness",
        cwd=tmp_path,
        env=isolated_env(tmp_path, contents),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert proc.stdin and proc.stdout and proc.stderr
    stderr_task = asyncio.create_task(proc.stderr.read())
    replies = []
    try:
        params = {"cwd": str(tmp_path), "mcpServers": []}
        if method == "session/load":
            params["sessionId"] = "absent"
        for i, operation, payload in [
            (1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}}),
            (2, method, params),
        ]:
            proc.stdin.write(
                (
                    json.dumps({
                        "jsonrpc": "2.0",
                        "id": i,
                        "method": operation,
                        "params": payload,
                    })
                    + "\n"
                ).encode()
            )
            await proc.stdin.drain()
            async with asyncio.timeout(5):
                while line := await proc.stdout.readline():
                    response = json.loads(line)
                    replies.append(response)
                    if response.get("id") == i:
                        break
                else:
                    pytest.fail("ACP exited before responding")
        assert replies[-1]["error"]["code"] == -31002
        assert_safe(json.dumps(replies), field)
    finally:
        if proc.returncode is None:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 2)
        except TimeoutError:
            proc.kill()
            await asyncio.wait_for(proc.wait(), 2)
        stderr = (await stderr_task).decode()
        assert "SYNTHETIC_PRIVATE_FIELD" not in stderr
        # ACP SDK may log the handled RequestError. Its chain must be safe.
        assert "input_value" not in stderr
