from __future__ import annotations

import asyncio
import sys

from mcp.client.stdio import stdio_client
import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.tools.mcp.tools import build_stdio_params


@pytest.mark.asyncio
async def test_render_settings_cross_the_real_stdio_process_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUJOCO_GL", "osmesa")
    monkeypatch.setenv("PYOPENGL_PLATFORM", "osmesa")
    monkeypatch.setenv("ROBO_TEST_UNRELATED_SECRET", "must-not-be-inherited")
    code = (
        "import json,os; print(json.dumps({'jsonrpc':'2.0','method':'env_probe',"
        "'params':{'renderer':os.getenv('MUJOCO_GL'),"
        "'platform':os.getenv('PYOPENGL_PLATFORM'),"
        "'unrelated':os.getenv('ROBO_TEST_UNRELATED_SECRET')}}),flush=True)"
    )
    params = build_stdio_params(
        [sys.executable, "-c", code], env=simulator_rendering_env()
    )
    async with stdio_client(params) as (reader, _):
        message = await asyncio.wait_for(reader.receive(), timeout=3)
        assert not isinstance(message, Exception)
        assert message.message.root.model_dump()["params"] == {
            "renderer": "osmesa",
            "platform": "osmesa",
            "unrelated": None,
        }
