from __future__ import annotations

import platform
import sys
from typing import Any, cast

import numpy as np
from pydantic import JsonValue
import pytest

from vibe.core.hardware import HardwareCommand, HardwareRuntime
from vibe.hardware_sim._pickplace_all import OBJECT_NAMES, goals, region_cloud
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import RegionInspectParameters, SimulatorSettings


def test_sort_selection_and_region_argument_boundaries(monkeypatch):
    monkeypatch.setenv("ROBO_SIM_TASK", "PickPlaceAll")
    assert SimulatorSettings.from_environment().task == "PickPlaceAll"
    with pytest.raises(ValueError, match="RGB-D"):
        RobosuiteSimulatorAdapter(task="PickPlaceAll")
    for invalid in ([0, 0, 513, 20], [0.1, 0, 10, 20], [False, 0, 10, 20]):
        with pytest.raises(ValueError):
            RegionInspectParameters.model_validate({
                "bbox_xyxy": invalid,
                "sequence": 1,
            })


def test_region_unprojection_only_uses_camera_data_and_public_workspace():
    rgb = np.zeros((32, 32, 3), dtype=np.uint8)
    depth = np.ones((32, 32))
    k = np.array([[1000, 0, 16], [0, 1000, 16], [0, 0, 1]])
    pose = np.eye(4)
    pose[:3, 3] = [0.1, -0.25, -0.1]
    result = region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))
    assert result["ok"] and result["count"] == 128
    assert result["units"] == "m" and result["frame"] == "world-z-up"
    np.testing.assert_allclose(np.array(result["points"])[:, 2], 0.9)
    depth[:] = np.nan
    empty = region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))
    assert not empty["ok"] and empty["points"] == []
    depth[:] = 0.92  # native floor at world Z .82 is excluded
    assert not region_cloud(rgb, depth, k, pose, (0, 0, 32, 32))["ok"]
    for bbox in ((10, 0, 3, 4), (0, 0, 33, 32), (0, 0, 0, 0)):
        with pytest.raises(ValueError, match="bbox"):
            region_cloud(rgb, depth, k, pose, bbox)
    with pytest.raises(ValueError, match="aligned"):
        region_cloud(rgb, depth[:2], k, pose, (0, 0, 2, 2))


@pytest.mark.asyncio
async def test_real_four_object_camera_order_grading_and_interlocks(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    pytest.importorskip("robosuite")
    adapter = RobosuiteSimulatorAdapter(
        task="PickPlaceAll",
        observation_mode="rgbd",
        geometry_library="h1-v8-v9",
        show_viewer=False,
        seed=2701,
        evidence_dir=tmp_path / "evidence",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        manifest = (await runtime.discover())[0]
        assert manifest.verifications[0].name == "sort_objects"
        assert any(
            a.name == "inspect_region" and not a.destructive for a in manifest.actions
        )
        state: dict[str, Any] = (
            await runtime.connect(device, run_id="sort-test")
        ).state
        assert state["perception"]["requires_region"]
        assert set(state["task_goal"]["destinations"]) == set(OBJECT_NAMES)
        assert (
            not {
                "Milk_pos",
                "Can_pos",
                "objects_in_bins",
                "object-state",
                "grasped",
                "cube_position",
            }
            & state.keys()
        )
        env: Any = adapter._environment
        for i, name in enumerate(OBJECT_NAMES):
            np.testing.assert_allclose(
                env.target_bin_placements[i, :2],
                goals()["destinations"][name]["center_xy"],
            )
        lease = await runtime.acquire_lease(device, owner="test", run_id="sort-test")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="sort-test")
        await runtime.execute(
            HardwareCommand(
                device_id=device, lease_id=lease.lease_id, action="gripper_open"
            ),
            run_id="sort-test",
        )
        assert await runtime.pending_verification_revisions()
        await runtime.verify(
            device,
            criterion="sort_objects",
            parameters={"order": ["can", "milk", "bread", "cereal"]},
            run_id="sort-test",
        )
        assert await runtime.pending_verification_revisions() == {}
        snapshot = await runtime.observe(device, run_id="sort-test")
        before_qpos = env.sim.data.qpos.copy()
        before_cycles = adapter._control_cycles_used
        # A fixed image crop only tests the API; never supplied to an autonomous trial.
        result = await adapter._apply_action(
            "inspect_region",
            {"sequence": snapshot.sequence, "bbox_xyxy": [60, 230, 95, 275]},
        )
        assert cast(dict[str, Any], result["perception"])["ok"]
        assert cast(dict[str, Any], result["perception"])["count"] <= 128
        assert adapter._control_cycles_used == before_cycles
        np.testing.assert_array_equal(before_qpos, env.sim.data.qpos)
        with pytest.raises(ValueError):
            await adapter._apply_action(
                "inspect_region",
                {
                    "sequence": snapshot.sequence,
                    "bbox_xyxy": [60, 230, 95, 275],
                    "object_id": 3,
                },
            )
        await adapter._apply_action("gripper_open", {})
        # Normally execute increments sequence; this direct adapter fixture emulates it.
        adapter._sequence += 1
        with pytest.raises(Exception, match="Stale"):
            await adapter._apply_action(
                "inspect_region",
                {"sequence": snapshot.sequence, "bbox_xyxy": [60, 230, 95, 275]},
            )
        requested = ["can", "milk", "bread", "cereal"]
        assert (
            await runtime.verify(device, criterion="sort_objects", run_id="sort-test")
        ).status == "failed"
        for name in requested:
            # Scorer-only fixture: truth never enters the actor observation or policy.
            i = OBJECT_NAMES.index(name)
            obj = env.objects[i]
            xy = goals()["destinations"][name]["center_xy"]
            pose = env.sim.data.get_joint_qpos(obj.joints[0]).copy()
            pose[:3] = [*xy, 0.82 - obj.bottom_offset[2] + 0.002]
            env.sim.data.set_joint_qpos(obj.joints[0], pose)
            env.sim.data.set_joint_qvel(obj.joints[0], np.zeros(6))
            env.sim.forward()
            assert (
                await runtime.verify(
                    device, criterion="sort_objects", run_id="sort-test"
                )
            ).status == "failed"
            for _ in range(60):
                adapter._step_once(adapter._zero_action())
        before_cycles = adapter._control_cycles_used
        report = await runtime.verify(
            device,
            criterion="sort_objects",
            parameters={"order": cast(JsonValue, requested)},
            run_id="sort-test",
        )
        assert report.status == "passed"
        assert cast(dict[str, Any], report.checks[-1].observed)["objects"] == requested
        assert adapter._control_cycles_used == before_cycles
        assert (
            await runtime.verify(
                device,
                criterion="sort_objects",
                parameters={"order": cast(JsonValue, list(reversed(requested)))},
                run_id="sort-test",
            )
        ).status == "failed"
        with pytest.raises(ValueError, match="exactly once"):
            adapter._sorting.verify(env, snapshot, ["can"] * 4)
        with monkeypatch.context() as patch:
            patch.setattr(env, "_check_grasp", lambda **kwargs: True)
            assert (
                await runtime.verify(
                    device, criterion="sort_objects", run_id="sort-test"
                )
            ).status == "failed"
        milk = env.objects[0]
        pose = env.sim.data.get_joint_qpos(milk.joints[0]).copy()
        pose[0] += 0.01
        env.sim.data.set_joint_qpos(milk.joints[0], pose)
        env.sim.forward()
        assert (
            await runtime.verify(device, criterion="sort_objects", run_id="sort-test")
        ).status == "failed"
        await adapter._apply_action("home", {})
        assert adapter._sorting._first == {}
        assert adapter._control_cycles_used == before_cycles
        assert (
            await runtime.verify(device, criterion="sort_objects", run_id="sort-test")
        ).status == "failed"
        await runtime.stop(device, reason="test", run_id="sort-test")
        with pytest.raises(Exception, match="not armed"):
            await adapter.execute(
                HardwareCommand(
                    device_id=device,
                    action="inspect_region",
                    lease_id=lease.lease_id,
                    parameters={
                        "sequence": adapter._sequence,
                        "bbox_xyxy": [0, 0, 100, 100],
                    },
                )
            )
    finally:
        await runtime.aclose()
