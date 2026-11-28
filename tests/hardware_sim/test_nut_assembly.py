from __future__ import annotations

import platform
import sys
from typing import Any, cast

import numpy as np
import pytest

from vibe.core.hardware import (
    HardwareCommand,
    HardwarePolicyError,
    HardwarePolicyRunner,
    HardwareRuntime,
)
from vibe.hardware_sim._nut_assembly import nut_goal, nut_region_cloud
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import SimulatorSettings


def test_nut_selection_and_camera_only_crop(monkeypatch):
    monkeypatch.setenv("ROBO_SIM_TASK", "NutAssemblySquare")
    assert SimulatorSettings.from_environment().task == "NutAssemblySquare"
    with pytest.raises(ValueError, match="RGB-D"):
        RobosuiteSimulatorAdapter(task="NutAssemblySquare")
    rgb = np.zeros((32, 32, 3), dtype=np.uint8)
    depth = np.ones((32, 32))
    k = np.array([[1000, 0, 16], [0, 1000, 16], [0, 0, 1]])
    pose = np.eye(4)
    pose[:3, 3] = [0, 0.15, -0.15]
    cloud = nut_region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))
    assert cloud["ok"] and cloud["count"] == 128
    assert cloud["version"] == "nut-table-rgbd-crop-v1"
    np.testing.assert_allclose(np.array(cloud["points"])[:, 2], 0.85)
    depth[:] = 0.97  # tabletop excluded
    assert not nut_region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))["ok"]
    depth[:] = np.nan
    assert not nut_region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))["points"]


@pytest.mark.asyncio
async def test_native_nut_contract_grading_and_failed_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    pytest.importorskip("robosuite")
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare",
        observation_mode="rgbd",
        show_viewer=False,
        seed=2801,
        evidence_dir=tmp_path / "evidence",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        manifest = (await runtime.discover())[0]
        assert manifest.verifications[0].name == "assemble_nut"
        assert "NutAssemblySquare" in str(manifest.metadata["perception_contract"])
        state = (await runtime.connect(device, run_id="nut")).state
        assert cast(dict[str, Any], state["perception"])["image_size_wh"] == [512, 512]
        assert (
            not {
                "SquareNut_pos",
                "SquareNut_quat",
                "object-state",
                "grasped",
                "cube_position",
            }
            & state.keys()
        )
        env = adapter._require_environment()
        np.testing.assert_allclose(
            env.sim.data.body_xpos[env.peg1_body_id][:2],
            nut_goal()["target_peg"]["center_xy"],
        )
        assert (
            await runtime.verify(device, criterion="assemble_nut", run_id="nut")
        ).status == "failed"
        cycles = adapter._control_cycles_used
        lease = await runtime.acquire_lease(device, owner="test", run_id="nut")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="nut")
        snap = await runtime.observe(device, run_id="nut")
        result = await runtime.execute(
            HardwareCommand(
                device_id=device,
                lease_id=lease.lease_id,
                action="inspect_region",
                parameters={
                    "sequence": snap.sequence,
                    "bbox_xyxy": [370, 130, 470, 215],
                },
            ),
            run_id="nut",
        )
        assert cast(dict[str, Any], result.result["perception"])["ok"]
        assert adapter._control_cycles_used == cycles
        with pytest.raises(Exception, match="Stale"):
            await adapter._apply_action(
                "inspect_region",
                {"sequence": snap.sequence, "bbox_xyxy": [370, 130, 470, 215]},
            )
        # Scorer fixture only: positions below never go into an actor policy.
        nut = env.nuts[0]
        pose = env.sim.data.get_joint_qpos(nut.joints[0]).copy()
        pose[:] = [0.23, 0.1, 0.8301, 1, 0, 0, 0]
        env.sim.data.set_joint_qpos(nut.joints[0], pose)
        env.sim.data.set_joint_qvel(nut.joints[0], np.zeros(6))
        env.sim.forward()
        assert (
            await runtime.verify(device, criterion="assemble_nut", run_id="nut")
        ).status == "failed"  # no stability history
        for _ in range(30):
            adapter._step_once(adapter._zero_action())
        before = adapter._control_cycles_used
        assert (
            await runtime.verify(device, criterion="assemble_nut", run_id="nut")
        ).status == "passed"
        assert adapter._control_cycles_used == before
        with monkeypatch.context() as patch:
            patch.setattr(env, "_check_grasp", lambda **kwargs: True)
            assert (
                await runtime.verify(device, criterion="assemble_nut", run_id="nut")
            ).status == "failed"
        # A rotated bore must contain the complete square peg, not just its axis.
        stable_pose = env.sim.data.get_joint_qpos(nut.joints[0]).copy()
        rotated = stable_pose.copy()
        rotated[3:] = [np.cos(np.pi / 8), 0, 0, np.sin(np.pi / 8)]
        rotated[0] += 0.001
        env.sim.data.set_joint_qpos(nut.joints[0], rotated)
        env.sim.forward()
        assert not adapter._nut._conditions(env)["peg_inside_seated_hole"]
        env.sim.data.set_joint_qpos(nut.joints[0], stable_pose)
        env.sim.forward()
        # Nearby is not inserted: native 3cm threshold alone is insufficient.
        pose = env.sim.data.get_joint_qpos(nut.joints[0]).copy()
        pose[0] += 0.015
        env.sim.data.set_joint_qpos(nut.joints[0], pose)
        env.sim.forward()
        assert env._check_success()
        assert (
            await runtime.verify(device, criterion="assemble_nut", run_id="nut")
        ).status == "failed"
        with pytest.raises(ValueError, match="no parameters"):
            await adapter.verify(device, "assemble_nut", {"threshold": 1})
        await adapter._apply_action("home", {})
        assert not adapter._nut._poses
        runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
        with pytest.raises(HardwarePolicyError, match="did not reach"):
            await runner.run(
                "move_to(target_xyz=[0.15,0.1,1.1],target_yaw_rad=0.0,max_steps=1)\ngripper_close()",
                device_id=device,
                lease_id=lease.lease_id,
                run_id="failed-stage",
            )
        import json

        events = [
            json.loads(line)
            for line in (tmp_path / "failed-stage.jsonl").read_text().splitlines()
        ]
        actions = [
            e["payload"]["action"] for e in events if e["kind"] == "command_started"
        ]
        assert actions == ["move_to"]
        assert any(e["kind"] == "stop_acknowledged" for e in events)
    finally:
        await runtime.aclose()
