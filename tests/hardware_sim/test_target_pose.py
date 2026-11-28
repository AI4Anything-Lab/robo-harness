from __future__ import annotations

import asyncio

import pytest

from vibe.hardware_sim._target_motion import run_target_motion
from vibe.hardware_sim.models import TargetMoveParameters, TargetMoveReport


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "end", ["step_limit", "time_limit", "cycle_budget", "cancelled", "reached"]
)
async def test_position_alone_cannot_complete_requested_orientation(end, monkeypatch):
    cycles = 0
    clock = 0.0
    reports: list[TargetMoveReport] = []

    async def advance(error):
        nonlocal cycles, clock
        cycles += 1
        clock += 1
        if end == "cancelled":
            raise asyncio.CancelledError

    monkeypatch.setattr(
        "vibe.hardware_sim._target_motion.time.monotonic", lambda: clock
    )
    request = TargetMoveParameters(
        target_xyz=(0, 0, 1),
        target_yaw_rad=0.0,
        max_steps=4,
        timeout_seconds=2 if end == "time_limit" else 30,
        settle_steps=2,
    )
    coroutine = run_target_motion(
        request,
        position=lambda: (0, 0, 1),
        advance=advance,
        orientation_error=lambda: 0.01 if end == "reached" and cycles >= 2 else 0.5,
        cycles_used=lambda: cycles,
        cycles_remaining=lambda: max(0, 2 - cycles) if end == "cycle_budget" else None,
        stopped=lambda: False,
        finish=reports.append,
    )
    if end == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await coroutine
    else:
        await coroutine
    result = reports[-1]
    assert result.reason == end
    assert result.reached == (end == "reached")
    assert (
        result.cycles
        == {
            "step_limit": 4,
            "time_limit": 2,
            "cycle_budget": 2,
            "cancelled": 1,
            "reached": 3,
        }[end]
    )
    assert result.orientation_error_rad == (0.01 if end == "reached" else 0.5)
    assert result.target_yaw_rad == 0.0


@pytest.mark.parametrize("yaw", [float("nan"), float("inf"), 4.0])
def test_pose_rejects_invalid_yaw(yaw):
    with pytest.raises(ValueError):
        TargetMoveParameters(target_xyz=(0, 0, 1), target_yaw_rad=yaw)


@pytest.mark.asyncio
async def test_real_pose_feedback_and_failed_rotation_blocks_close(
    tmp_path, monkeypatch
):
    import json
    import platform
    import sys

    import numpy as np
    from scipy.spatial.transform import Rotation

    from vibe.core.hardware import (
        HardwarePolicyError,
        HardwarePolicyRunner,
        HardwareRuntime,
    )
    from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter

    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        show_viewer=False,
        observation_mode="rgbd",
        seed=2701,
        evidence_dir=tmp_path / "evidence",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        await runtime.connect(device, run_id="pose")
        lease = await runtime.acquire_lease(device, owner="test", run_id="pose")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="pose")
        runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
        result = await runner.run(
            "move_to(target_xyz=[0.05,0,1.1],target_yaw_rad=0.0,max_steps=200)",
            device_id=device,
            lease_id=lease.lease_id,
            run_id="pose",
        )
        motion = TargetMoveReport.model_validate(result.receipts[0].result["motion"])
        assert motion.reached
        assert motion.orientation_error_rad is not None
        assert motion.orientation_error_rad < 0.05
        rotation = Rotation.from_quat(
            result.snapshot.state["end_effector_quaternion_xyzw"]
        ).as_matrix()
        np.testing.assert_allclose(rotation, np.diag([1, -1, -1]), atol=0.05)
        # Compare the controlled grip site, not Robosuite's legacy wrist-body quaternion.
        env = adapter._require_environment()
        site_id = env.robots[0].eef_site_id["right"]
        np.testing.assert_allclose(
            rotation, env.sim.data.site_xmat[site_id].reshape(3, 3), atol=1e-6
        )
        with pytest.raises(HardwarePolicyError, match="did not reach"):
            await runner.run(
                "move_to(target_xyz=[0.05,0,1.1],target_yaw_rad=1.5,max_steps=1)\ngripper_close()",
                device_id=device,
                lease_id=lease.lease_id,
                run_id="pose-fail",
            )
        trace = [
            json.loads(line)
            for line in (tmp_path / "pose-fail.jsonl").read_text().splitlines()
        ]
        assert [
            e["payload"]["action"] for e in trace if e["kind"] == "command_started"
        ] == ["move_to"]
        assert not adapter._armed
    finally:
        await runtime.aclose()
