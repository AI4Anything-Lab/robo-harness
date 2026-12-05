from __future__ import annotations

import platform
import sys
from typing import Any, cast

import pytest

from vibe.core.hardware import HardwareRuntime
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import SimulatorSettings


@pytest.mark.asyncio
async def test_two_nut_workcell_exposes_visual_contract_and_partial_verification(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    pytest.importorskip("robosuite")
    monkeypatch.setenv("ROBO_SIM_TASK", "NutAssembly")
    assert SimulatorSettings.from_environment().task == "NutAssembly"
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssembly", observation_mode="rgbd", show_viewer=False, seed=2901
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    try:
        manifest = (await runtime.discover())[0]
        assert manifest.metadata["default_verification"] == "assemble_nuts"
        assert {a.name for a in manifest.actions} >= {
            "inspect_region",
            "preview_motion",
        }
        state = (await runtime.connect("mujoco-panda-1", run_id="pair")).state
        goal = cast(dict[str, Any], state["task_goal"])
        assert set(goal["objects"]) == {"square", "round"}
        assert goal["objects"]["square"]["target_peg"]["center_xy"] == [0.23, 0.1]
        assert goal["objects"]["round"]["target_peg"]["center_xy"] == [0.23, -0.1]
        assert (
            not {"SquareNut_pos", "RoundNut_pos", "object-state", "grasped"}
            & state.keys()
        )
        assert (
            cast(dict[str, Any], state["scene_initialization"])["reason"] == "settled"
        )
        report = await runtime.verify(
            "mujoco-panda-1", criterion="assemble_nuts", run_id="pair"
        )
        assert report.status == "failed"
        assert {c.name for c in report.checks} >= {
            "square_stable_insertion",
            "round_stable_insertion",
        }
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
async def test_pair_verification_requires_current_correct_released_parts(
    tmp_path, monkeypatch
):
    import numpy as np

    from vibe.core.hardware import HardwareCommand

    monkeypatch.setattr(
        sys, "platform", "darwin" if platform.system() == "Darwin" else "linux"
    )
    pytest.importorskip("robosuite")
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssembly", observation_mode="rgbd", show_viewer=False, seed=2901
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        await runtime.discover()
        await runtime.connect(device, run_id="pair-grade")
        lease = await runtime.acquire_lease(device, owner="test", run_id="pair-grade")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="pair-grade")
        env = adapter._require_environment()

        def place(index, xyz, quat=(1, 0, 0, 0)):
            # Third-party simulator fixture only, never an actor policy/input.
            joint = env.nuts[index].joints[0]
            env.sim.data.set_joint_qpos(joint, np.array([*xyz, *quat]))
            env.sim.data.set_joint_qvel(joint, np.zeros(6))
            env.sim.forward()

        async def settle():
            await runtime.execute(
                HardwareCommand(
                    device_id=device, lease_id=lease.lease_id, action="gripper_open"
                ),
                run_id="pair-grade",
            )

        async def grade():
            return await runtime.verify(
                device, criterion="assemble_nuts", run_id="pair-grade"
            )

        def passed(report, prefix):
            return all(
                c.status == "passed" for c in report.checks if c.name.startswith(prefix)
            )

        def bore(report, prefix):
            return next(
                c.status == "passed"
                for c in report.checks
                if c.name == prefix + "_peg_inside_seated_hole"
            )

        place(0, (0.23, 0.1, 0.8301))
        await settle()
        partial = await grade()
        assert partial.status == "failed"
        assert passed(partial, "square_") and not passed(partial, "round_")
        # Round bore is larger than square: 7mm lateral offset still fits its peg.
        place(1, (0.237, -0.1, 0.8301))
        assert bore(await grade(), "round")
        assert (await grade()).status == "failed"  # No round-part stability history.
        await settle()
        before = adapter._control_cycles_used
        assert (await grade()).status == "passed"
        assert adapter._control_cycles_used == before
        with monkeypatch.context() as patch:
            patch.setattr(
                env, "_check_grasp", lambda **kw: kw["object_geoms"] is env.nuts[1]
            )
            assert (await grade()).status == "failed"
        # Correct shape-to-peg pairing is mandatory, even if the bore can fit.
        place(1, (0.23, 0.1, 0.8301))
        assert not bore(await grade(), "round")
        assert (await grade()).status == "failed"
        # Native on_peg is only a 3cm proximity check, insufficient for insertion.
        place(1, (0.245, -0.1, 0.8301))
        assert env._check_success()
        assert not bore(await grade(), "round")
        # Offset + tilt fits the projected center but clips a face of the bore.
        a = np.radians(4) / 2
        place(1, (0.241, -0.1, 0.8301), (np.cos(a), 0, np.sin(a), 0))
        assert not bore(await grade(), "round")
        place(1, (0.23, -0.1, 0.8301))
        await settle()
        assert (await grade()).status == "passed"
        # Earlier square success must be rechecked after handling the round part.
        place(0, (0.245, 0.1, 0.8301))
        assert not passed(await grade(), "square_")
        assert (await grade()).status == "failed"
        with pytest.raises(ValueError, match="no parameters"):
            await adapter.verify(device, "assemble_nuts", {"skip_round": True})
        await runtime.execute(
            HardwareCommand(device_id=device, lease_id=lease.lease_id, action="home"),
            run_id="pair-grade",
        )
        assert (await grade()).status == "failed"
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
async def test_second_nut_must_settle_before_any_observation(tmp_path, monkeypatch):
    import numpy as np

    monkeypatch.setattr(
        sys, "platform", "darwin" if platform.system() == "Darwin" else "linux"
    )
    pytest.importorskip("robosuite")
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssembly",
        observation_mode="rgbd",
        show_viewer=False,
        seed=2901,
        recording_dir=tmp_path / "recordings",
    )
    # Fault injection at the third-party physics velocity boundary: the square
    # is quiet but the round part never settles. No half-ready snapshot is valid.
    adapter._ensure_environment()
    env = adapter._require_environment()
    round_joint = env.nuts[1].joints[0]
    monkeypatch.setattr(
        env.sim.data,
        "get_joint_qvel",
        lambda joint: np.ones(6) if joint == round_joint else np.zeros(6),
    )
    try:
        with pytest.raises(
            RuntimeError, match="initialization failed: (cycle_limit|time_limit)"
        ):
            await adapter.connect("mujoco-panda-1")
        with pytest.raises(RuntimeError, match="not connected"):
            await adapter.observe("mujoco-panda-1")
        assert not list(tmp_path.rglob("*.mp4"))
    finally:
        await adapter.aclose()
