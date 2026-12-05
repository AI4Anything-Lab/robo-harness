from __future__ import annotations

import platform
import sys
from typing import Any, cast

import numpy as np
import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.hardware import HardwareCommand
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import SceneInitializationReport


@pytest.fixture(autouse=True)
def native_platform(monkeypatch):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [2811, 2812, 2813, 2821, 2822])
async def test_first_observation_remains_valid_when_first_action_advances_gravity(seed):
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare", seed=seed, observation_mode="rgbd", show_viewer=False
    )
    try:
        snapshot = await adapter.connect("mujoco-panda-1")
        env = adapter._require_environment()
        joint = env.nuts[0].joints[0]
        # Private state is an independent test oracle only, never actor input.
        initial = env.sim.data.get_joint_qpos(joint).copy()
        await adapter.arm("mujoco-panda-1")
        await adapter.execute(
            HardwareCommand(
                device_id="mujoco-panda-1", lease_id="test", action="gripper_open"
            )
        )
        final = env.sim.data.get_joint_qpos(joint).copy()
        assert abs(final[2] - initial[2]) < 0.002, (initial[2], final[2])
        assert "SquareNut_pos" not in snapshot.state
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
async def test_settled_camera_budget_recording_reconnect_and_home(tmp_path):
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare",
        seed=2812,
        observation_mode="rgbd",
        show_viewer=False,
        max_control_cycles=20,
        recording_dir=tmp_path / "recordings",
        evidence_dir=tmp_path / "evidence",
        presentation="industrial",
    )
    try:
        first = await adapter.connect("mujoco-panda-1")
        env = adapter._require_environment()
        initialization = SceneInitializationReport.model_validate(
            first.state["scene_initialization"]
        )
        assert initialization.reason == "settled"
        assert initialization.cycles >= 20
        assert first.state["control_cycles_used"] == 0
        assert first.state["control_cycles_remaining"] == 20
        assert not adapter._nut._poses  # No free task-verification history from warmup.
        cached = adapter._observation.copy()
        fresh = env._get_observations(force_update=True)
        np.testing.assert_array_equal(
            cached["agentview_image"], fresh["agentview_image"]
        )
        np.testing.assert_array_equal(
            cached["agentview_depth"], fresh["agentview_depth"]
        )
        before = env.sim.data.qpos.copy()
        time_before = env.sim.data.time
        await adapter.connect("mujoco-panda-1")
        assert env.sim.data.time == time_before
        np.testing.assert_array_equal(env.sim.data.qpos, before)
        await adapter.arm("mujoco-panda-1")
        await adapter.execute(
            HardwareCommand(
                device_id="mujoco-panda-1", lease_id="test", action="gripper_open"
            )
        )
        assert adapter._control_cycles_used == 20
        # Existing home authorization/reset semantics stay unchanged; initialization
        # neither renews nor consumes the actor's exhausted control budget.
        await adapter.execute(
            HardwareCommand(device_id="mujoco-panda-1", lease_id="test", action="home")
        )
        assert adapter._control_cycles_used == 20
        assert adapter._cycles_remaining() == 0
        assert adapter._scene_initialized
        assert not adapter._nut._poses
        joint = env.nuts[0].joints[0]
        assert 0.825 < env.sim.data.get_joint_qpos(joint)[2] < 0.835
        assert (
            not (await adapter.verify("mujoco-panda-1", "assemble_nut", {})).status
            == "passed"
        )
    finally:
        await adapter.aclose()
    import json

    import mujoco

    mujoco_api = cast(Any, mujoco)

    scene = next((tmp_path / "recordings").glob("scene-*"))
    meta = json.loads((scene / "metadata.json").read_text())
    states = np.fromfile(scene / "states.f64", dtype="<f8").reshape(-1, meta["width"])
    model = mujoco_api.MjModel.from_binary_path(str(scene / "scene.mjb"))
    data = mujoco_api.MjData(model)
    data.qpos[:] = states[0, : model.nq]
    mujoco_api.mj_forward(model, data)
    bid = mujoco_api.mj_name2id(model, mujoco_api.mjtObj.mjOBJ_BODY, "SquareNut_main")
    assert 0.825 < data.xpos[bid, 2] < 0.835  # First recorded frame already settled.


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["cycle_limit", "time_limit", "cancelled"])
async def test_initialization_is_bounded_and_cancellable(outcome, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import Mock

    from vibe.hardware_sim import _scene_initialization as init

    clock = 0.0
    count = 0

    def step(action):
        nonlocal clock, count
        assert not np.any(action)
        count += 1
        clock += 3 if outcome == "time_limit" else 0.001

    env = SimpleNamespace(
        action_spec=(np.zeros(7), np.ones(7)),
        control_timestep=0.05,
        nuts=[SimpleNamespace(joints=["nut"])],
        step=step,
        sim=SimpleNamespace(
            data=SimpleNamespace(get_joint_qvel=Mock(return_value=np.ones(6)))
        ),
    )
    monkeypatch.setattr(init, "time", SimpleNamespace(monotonic=lambda: clock))
    call = init.settle_nut_scene(
        env, cancelled=lambda: outcome == "cancelled" and count >= 3
    )
    if outcome == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await call
        assert count == 3
    else:
        result = await call
        assert result.reason == outcome
        assert result.cycles == (40 if outcome == "cycle_limit" else 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", ["task", "stop", "disconnect", "unsettled"])
@pytest.mark.parametrize("scene_task", ["NutAssemblySquare", "NutAssembly"])
async def test_incomplete_initialization_never_publishes_and_closes_environment(
    cancel, scene_task, monkeypatch
):
    import asyncio
    from unittest.mock import Mock

    from vibe.hardware_sim import _scene_initialization as init
    from vibe.hardware_sim.models import SceneInitializationReport

    adapter = RobosuiteSimulatorAdapter(
        task=scene_task, observation_mode="rgbd", show_viewer=False
    )
    environment = Mock()
    adapter._environment = environment
    render = Mock()
    monkeypatch.setattr(adapter, "_render", render)
    entered = asyncio.Event()

    async def settle(env, *, cancelled):
        entered.set()
        if cancel == "unsettled":
            return SceneInitializationReport(
                reason="cycle_limit",
                cycles=40,
                simulated_seconds=2,
                elapsed_seconds=0.1,
            )
        while not cancelled():
            await asyncio.sleep(0)
        raise asyncio.CancelledError

    monkeypatch.setattr(init, "settle_nut_scene", settle)
    task = asyncio.create_task(adapter.connect("mujoco-panda-1"))
    await entered.wait()
    if cancel != "unsettled":
        with pytest.raises(RuntimeError, match="initialization is in progress"):
            await adapter.connect("mujoco-panda-1")
    if cancel == "disconnect":
        await adapter.disconnect("mujoco-panda-1")
    if cancel == "task":
        task.cancel()
    elif cancel == "stop":
        assert (
            await adapter.stop("mujoco-panda-1", "cancel initialization")
        ).acknowledged
    with pytest.raises(
        asyncio.CancelledError if cancel != "unsettled" else RuntimeError
    ):
        await task
    render.assert_not_called()
    environment.close.assert_called_once()
    assert adapter._environment is None
    assert not adapter._connected and not adapter._armed


@pytest.mark.asyncio
async def test_observe_is_blocked_during_home_initialization(monkeypatch):
    import asyncio

    from vibe.hardware_sim import _scene_initialization as init

    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare", seed=2812, observation_mode="rgbd", show_viewer=False
    )
    try:
        await adapter.connect("mujoco-panda-1")
        await adapter.arm("mujoco-panda-1")
        entered = asyncio.Event()

        async def settle(env, *, cancelled):
            entered.set()
            while not cancelled():
                await asyncio.sleep(0)
            raise asyncio.CancelledError

        monkeypatch.setattr(init, "settle_nut_scene", settle)
        task = asyncio.create_task(
            adapter.execute(
                HardwareCommand(
                    device_id="mujoco-panda-1", lease_id="test", action="home"
                )
            )
        )
        await entered.wait()
        with pytest.raises(RuntimeError, match="initialization is not complete"):
            await adapter.observe("mujoco-panda-1")
        with pytest.raises(RuntimeError, match="initialization is not complete"):
            await adapter.arm("mujoco-panda-1")
        await adapter.stop("mujoco-panda-1", "test")
        with pytest.raises(asyncio.CancelledError):
            await task
        assert adapter._environment is None and not adapter._connected
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
@pytest.mark.timeout(30)
async def test_settled_first_observation_through_real_mcp_and_policy(tmp_path):
    from pathlib import Path

    from vibe.core.hardware import (
        HardwarePolicyRunner,
        HardwareRuntime,
        MCPStdioDeviceAdapter,
    )
    from vibe.core.tools.mcp.pool import MCPConnectionPool

    pool = MCPConnectionPool()
    adapter = MCPStdioDeviceAdapter(
        adapter_id="robo-mujoco",
        command=[sys.executable, "-m", "vibe.hardware_sim.entrypoint"],
        pool=pool,
        cwd=str(Path.cwd()),
        startup_timeout_sec=20,
        tool_timeout_sec=20,
        env={
            **simulator_rendering_env(),
            "ROBO_SIM_TASK": "NutAssemblySquare",
            "ROBO_SIM_SEED": "2822",
            "ROBO_SIM_HEADLESS": "1",
            "ROBO_SIM_OBSERVATION_MODE": "rgbd",
            "ROBO_SIM_GEOMETRY_LIBRARY": "h1-v8-v9",
            "ROBO_SIM_MAX_CONTROL_CYCLES": "20",
        },
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    try:
        state = (await runtime.connect("mujoco-panda-1", run_id="init")).state
        initialization = SceneInitializationReport.model_validate(
            state["scene_initialization"]
        )
        assert initialization.reason == "settled"
        assert (
            state["control_cycles_used"] == 0
            and state["control_cycles_remaining"] == 20
        )
        assert not {"SquareNut_pos", "grasped", "cube_position"} & state.keys()
        lease = await runtime.acquire_lease(
            "mujoco-panda-1", owner="test", run_id="init"
        )
        await runtime.arm("mujoco-panda-1", lease_id=lease.lease_id, run_id="init")
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            "gripper_open()\ns = observe()\nprint(s['state']['scene_initialization']['reason'])\nverify('assemble_nut')",
            device_id="mujoco-panda-1",
            lease_id=lease.lease_id,
            run_id="init",
        )
        assert result.stdout == ["settled"]
        assert result.snapshot.state["control_cycles_used"] == 20
        assert (
            result.task_outcome == "failed"
        )  # Startup stability never equals assembly.
        assert (
            await runtime.stop("mujoco-panda-1", reason="test finished", run_id="init")
        ).acknowledged
    finally:
        await runtime.aclose()
        await pool.aclose()
