from __future__ import annotations

from pathlib import Path
import platform
import sys
from typing import Literal

import numpy as np
import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.hardware import (
    HardwarePolicyRunner,
    HardwareRuntime,
    MCPStdioDeviceAdapter,
)
from vibe.core.tools.mcp.pool import MCPConnectionPool
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import SimulatorSettings


@pytest.mark.parametrize("task", ["Lift", "Stack", "PickPlace"])
def test_server_defaults_enable_h1_and_explicit_off_wins(task, monkeypatch):
    monkeypatch.setenv("ROBO_SIM_TASK", task)
    monkeypatch.delenv("ROBO_SIM_OBSERVATION_MODE", raising=False)
    monkeypatch.delenv("ROBO_SIM_GEOMETRY_LIBRARY", raising=False)
    settings = SimulatorSettings.from_environment()
    assert settings.task == task
    assert settings.observation_mode == "rgbd"
    assert settings.geometry_library == "h1-v8-v9"
    assert SimulatorSettings().geometry_library == "h1-v8-v9"
    assert SimulatorSettings().observation_mode == "rgbd"
    monkeypatch.setenv("ROBO_SIM_GEOMETRY_LIBRARY", "off")
    assert SimulatorSettings.from_environment().geometry_library == "off"


@pytest.mark.parametrize("task", ["Stack", "PickPlace"])
def test_h1_still_requires_rgbd(task):
    with pytest.raises(ValueError, match="RGB-D"):
        RobosuiteSimulatorAdapter(task=task, geometry_library="h1-v8-v9")


@pytest.mark.asyncio
@pytest.mark.timeout(45)
@pytest.mark.parametrize("task", ["Stack", "PickPlace"])
async def test_cross_task_h1_preserves_initial_state_and_perception(
    task, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    states = []
    clouds = []
    for library in ("off", "h1-v8-v9"):
        adapter = RobosuiteSimulatorAdapter(
            task=task,
            show_viewer=False,
            observation_mode="rgbd",
            geometry_library=library,
            seed=2301,
            evidence_dir=tmp_path / library,
        )
        try:
            snapshot = await adapter.connect("mujoco-panda-1")
            manifest = (await adapter.discover())[0]
            assert manifest.metadata["geometry_library"] == library
            assert bool(manifest.metadata["geometry_notes"]) == (library != "off")
            assert adapter._environment is not None
            states.append(adapter._environment.sim.get_state().flatten().copy())
            perception = snapshot.state["perception"]
            support = snapshot.state.get("support_perception", {})
            assert isinstance(perception, dict)
            assert isinstance(support, dict)
            clouds.append([
                perception["points"],
                perception["intrinsics"],
                perception["camera_to_world"],
                snapshot.state.get("task_goal"),
                support.get("points"),
            ])
            assert (
                not {"cube_position", "cubeA_pos", "cubeB_pos", "Can_pos", "grasped"}
                & snapshot.state.keys()
            )
        finally:
            await adapter.aclose()
    np.testing.assert_array_equal(states[0], states[1])
    assert clouds[0] == clouds[1]


@pytest.mark.asyncio
@pytest.mark.timeout(45)
@pytest.mark.parametrize("task", ["Lift", "Stack", "PickPlace"])
async def test_cross_task_h1_through_real_mcp(
    task: Literal["Lift", "Stack", "PickPlace"],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("ROBO_SIM_GEOMETRY_LIBRARY", raising=False)
    monkeypatch.delenv("ROBO_SIM_OBSERVATION_MODE", raising=False)
    pool = MCPConnectionPool()
    adapter = MCPStdioDeviceAdapter(
        adapter_id="robo-mujoco",
        command=[sys.executable, "-m", "vibe.hardware_sim.entrypoint"],
        pool=pool,
        env={
            **simulator_rendering_env(),
            "ROBO_SIM_TASK": task,
            "ROBO_SIM_HEADLESS": "1",
            "ROBO_SIM_SEED": "2301",
            "ROBO_EVIDENCE_DIR": str(tmp_path / "evidence"),
        },
        cwd=str(Path.cwd()),
        startup_timeout_sec=30,
        tool_timeout_sec=30,
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    criterion = {
        "Lift": "lift_object",
        "Stack": "stack_objects",
        "PickPlace": "place_object",
    }[task]
    try:
        await runtime.connect("mujoco-panda-1", run_id="cross-task")
        lease = await runtime.acquire_lease(
            "mujoco-panda-1", owner="test", run_id="cross-task"
        )
        await runtime.arm(
            "mujoco-panda-1", lease_id=lease.lease_id, run_id="cross-task"
        )
        source = 's = observe()\ng = resting_geometry(s["state"]["perception"]["points"])\nprint(g["ok"])\n'
        if task == "Stack":
            source += 'g = resting_geometry(s["state"]["support_perception"]["points"])\nprint(g["ok"])\n'
        source += f'verify("{criterion}")'
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            source,
            device_id="mujoco-panda-1",
            lease_id=lease.lease_id,
            run_id="cross-task",
        )
        assert result.stdout == (["true", "true"] if task == "Stack" else ["true"])
        assert result.geometry_library == "h1-v8-v9"
        assert result.task_outcome == "failed"
        assert result.action_count == 0
        stopped = await runtime.stop(
            "mujoco-panda-1", reason="test done", run_id="cross-task"
        )
        assert stopped.acknowledged
        await runtime.release_lease(
            "mujoco-panda-1", lease_id=lease.lease_id, run_id="cross-task"
        )
    finally:
        await runtime.aclose()
        await pool.aclose()
