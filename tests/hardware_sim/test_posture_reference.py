from __future__ import annotations

import platform
import sys

import pytest

from vibe.core.hardware import HardwarePolicyRunner, HardwareRuntime
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import TargetMoveReport


@pytest.mark.asyncio
async def test_recorded_joint_limit_pose_reaches_without_extra_cycles(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare",
        observation_mode="rgbd",
        show_viewer=False,
        seed=2812,
        posture_control="joint_aware",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        await runtime.connect(device, run_id="posture")
        lease = await runtime.acquire_lease(device, owner="test", run_id="posture")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="posture")
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            "move_to(target_xyz=[-0.1673,0.1608,1.02],target_yaw_rad=-1.34,max_steps=150)",
            device_id=device,
            lease_id=lease.lease_id,
            run_id="posture",
        )
        motion = TargetMoveReport.model_validate(result.receipts[0].result["motion"])
        assert motion.posture_reference_used
        assert motion.reached
        assert motion.cycles <= 150
        assert motion.error_max_m < 0.006
        assert motion.orientation_error_rad is not None
        assert motion.orientation_error_rad < 0.05
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["time_limit", "cancelled", "cycle_budget"])
async def test_preparation_shares_deadline_and_cannot_act_after_stop(end, monkeypatch):
    import asyncio

    from vibe.hardware_sim._target_motion import run_target_motion
    from vibe.hardware_sim.models import TargetMoveParameters

    clock = 0.0
    prepared = False
    reports = []

    async def prepare():
        nonlocal clock, prepared
        prepared = True
        if end == "cancelled":
            raise asyncio.CancelledError
        clock = 2.0

    async def advance(error):
        pytest.fail("Preparation must not allow any action past the boundary")

    monkeypatch.setattr(
        "vibe.hardware_sim._target_motion.time.monotonic", lambda: clock
    )
    motion = run_target_motion(
        TargetMoveParameters(target_xyz=(0, 0, 1), timeout_seconds=1),
        position=lambda: (0, 0, 0),
        advance=advance,
        cycles_used=lambda: 0,
        cycles_remaining=lambda: 0 if end == "cycle_budget" else None,
        stopped=lambda: False,
        finish=reports.append,
        prepare=prepare,
    )
    if end == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await motion
    else:
        await motion
    assert reports[0].reason == end
    assert reports[0].cycles == 0
    assert prepared == (end != "cycle_budget")


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["reached", "cancelled", "error"])
async def test_native_reference_restored_on_every_exit(end, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import numpy as np

    from vibe.hardware_sim.models import TargetMoveParameters, TargetMoveReport

    controller = SimpleNamespace(initial_joint=np.arange(7, dtype=float))
    original = controller.initial_joint.copy()
    robot = SimpleNamespace(
        composite_controller=SimpleNamespace(part_controllers={"right": controller}),
        _ref_joint_pos_indexes=list(range(7)),
        _ref_joint_indexes=list(range(7)),
        eef_site_id={"right": 0},
    )
    adapter = RobosuiteSimulatorAdapter(
        show_viewer=False, posture_control="joint_aware"
    )
    adapter._environment = SimpleNamespace(
        robots=[robot],
        sim=SimpleNamespace(
            model=SimpleNamespace(_model=None),
            data=SimpleNamespace(qpos=original.copy()),
        ),
    )
    monkeypatch.setattr(
        "vibe.hardware_sim._posture.joint_reference", lambda *a, **k: [0.1] * 7
    )

    async def run(request, **kwargs):
        await kwargs["prepare"]()
        np.testing.assert_array_equal(controller.initial_joint, [0.1] * 7)
        if end == "cancelled":
            raise asyncio.CancelledError
        if end == "error":
            raise RuntimeError("injected")
        return TargetMoveReport(
            reached=True,
            reason="reached",
            target_xyz=(0, 0, 1),
            position_xyz=(0, 0, 1),
            error_xyz=(0, 0, 0),
            error_max_m=0,
            cycles=3,
            settled_cycles=3,
            elapsed_seconds=0.1,
        )

    monkeypatch.setattr("vibe.hardware_sim.adapter.run_target_motion", run)
    request = TargetMoveParameters(target_xyz=(0, 0, 1), target_yaw_rad=0)
    if end != "reached":
        with pytest.raises(
            asyncio.CancelledError if end == "cancelled" else RuntimeError
        ):
            await adapter._move_to(request)
    else:
        assert (await adapter._move_to(request)).posture_reference_used
    np.testing.assert_array_equal(controller.initial_joint, original)
