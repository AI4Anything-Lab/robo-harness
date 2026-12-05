from __future__ import annotations

import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.hardware import (
    HardwarePolicyError,
    HardwarePolicyRunner,
    HardwareRuntime,
)
from vibe.hardware_sim import RobosuiteSimulatorAdapter
from vibe.hardware_sim.adapter import RobosuiteSimulatorError
from vibe.hardware_sim.models import SimulatorSettings


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("library", ["off", "h1-v8-v9"])
@pytest.mark.asyncio
async def test_surface_manifest_switch_is_independent_of_h1(enabled, library):
    adapter = RobosuiteSimulatorAdapter(
        observation_mode="rgbd",
        geometry_library=library,
        surface_inspection=enabled,
        show_viewer=False,
    )
    manifest = (await adapter.discover())[0]
    assert ("inspect_surface" in {a.name for a in manifest.actions}) is enabled
    assert manifest.metadata["geometry_library"] == library
    assert manifest.metadata["surface_inspection"] is enabled


@pytest.mark.parametrize(
    "source",
    [
        "inspect_surface(bbox_xyxy=[0,0,80,80], sequence=0)\ngripper_close()",
        'act("inspect_surface", bbox_xyxy=[0,0,80,80], sequence=0)\ngripper_close()',
    ],
)
@pytest.mark.asyncio
async def test_disabled_surface_policy_cannot_dispatch_later_actions(
    source, tmp_path, monkeypatch
):
    adapter = RobosuiteSimulatorAdapter(
        observation_mode="rgbd",
        geometry_library="h1-v8-v9",
        surface_inspection=False,
        show_viewer=False,
    )

    async def unexpected(*args, **kwargs):
        pytest.fail("Disabled surface query must fail before any dispatch")

    monkeypatch.setattr(adapter, "execute", unexpected)
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
    with pytest.raises(
        HardwarePolicyError, match="allowed function name|Unsupported device action"
    ):
        await runner.run(
            source, device_id="mujoco-panda-1", lease_id="unused", run_id="off"
        )
    await runtime.aclose()


@pytest.mark.asyncio
async def test_disabled_surface_rejects_direct_adapter_path_before_observation(
    monkeypatch,
):
    adapter = RobosuiteSimulatorAdapter(
        observation_mode="rgbd", surface_inspection=False
    )

    def unexpected():
        pytest.fail("Disabled query must not read or fit the frame")

    monkeypatch.setattr(adapter, "_camera_perception", unexpected)
    with pytest.raises(RobosuiteSimulatorError, match="disabled"):
        await adapter._apply_action(
            "inspect_surface", {"bbox_xyxy": [0, 0, 80, 80], "sequence": 0}
        )


@pytest.mark.parametrize("value,expected", [("false", False), ("true", True)])
def test_surface_setting_from_environment(monkeypatch, value, expected):
    monkeypatch.setenv("ROBO_SIM_SURFACE_INSPECTION", value)
    assert SimulatorSettings.from_environment().surface_inspection is expected


def test_surface_setting_default_and_invalid(monkeypatch):
    monkeypatch.delenv("ROBO_SIM_SURFACE_INSPECTION", raising=False)
    assert SimulatorSettings.from_environment().surface_inspection is True
    monkeypatch.setenv("ROBO_SIM_SURFACE_INSPECTION", "typo")
    with pytest.raises(ValueError):
        SimulatorSettings.from_environment()


@pytest.mark.asyncio
async def test_surface_switch_changes_only_manifest_capability():
    manifests = []
    for enabled in [False, True]:
        adapter = RobosuiteSimulatorAdapter(
            observation_mode="rgbd",
            geometry_library="h1-v8-v9",
            surface_inspection=enabled,
            show_viewer=False,
        )
        manifest = (await adapter.discover())[0].model_dump(mode="json")
        manifest["actions"] = [
            a for a in manifest["actions"] if a["name"] != "inspect_surface"
        ]
        manifest["metadata"].pop("surface_inspection")
        manifests.append(manifest)
    assert manifests[0] == manifests[1]


@pytest.mark.asyncio
@pytest.mark.timeout(30)
async def test_disabled_surface_setting_crosses_real_stdio_mcp(tmp_path):
    from pathlib import Path
    import sys

    from vibe.core.hardware import MCPStdioDeviceAdapter
    from vibe.core.tools.mcp.pool import MCPConnectionPool

    pool = MCPConnectionPool()
    adapter = MCPStdioDeviceAdapter(
        adapter_id="robo-mujoco",
        command=[sys.executable, "-m", "vibe.hardware_sim.entrypoint"],
        pool=pool,
        env={
            **simulator_rendering_env(),
            "ROBO_SIM_HEADLESS": "true",
            "ROBO_SIM_OBSERVATION_MODE": "rgbd",
            "ROBO_SIM_GEOMETRY_LIBRARY": "h1-v8-v9",
            "ROBO_SIM_SURFACE_INSPECTION": "false",
        },
        cwd=str(Path.cwd()),
        startup_timeout_sec=20,
        tool_timeout_sec=20,
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    try:
        manifest = (await runtime.discover())[0]
        assert "inspect_surface" not in {a.name for a in manifest.actions}
        assert manifest.metadata["geometry_library"] == "h1-v8-v9"
        assert manifest.metadata["surface_inspection"] is False
    finally:
        await runtime.aclose()
        await pool.aclose()
