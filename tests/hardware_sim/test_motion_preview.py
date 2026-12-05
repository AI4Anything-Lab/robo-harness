from __future__ import annotations

import platform
import sys
from typing import Any, cast

import numpy as np
import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.hardware import HardwarePolicyRunner, HardwareRuntime
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter


@pytest.mark.asyncio
async def test_visual_estimate_can_reject_bad_yaw_and_preview_equivalent_transfer_without_moving(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare",
        seed=2812,
        observation_mode="rgbd",
        show_viewer=False,
        posture_control="legacy",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    try:
        await runtime.connect("mujoco-panda-1", run_id="preview")
        lease = await runtime.acquire_lease(
            "mujoco-panda-1", owner="test", run_id="preview"
        )
        await runtime.arm("mujoco-panda-1", lease_id=lease.lease_id, run_id="preview")
        env = adapter._require_environment()
        before_q = env.sim.data.qpos.copy()
        before_v = env.sim.data.qvel.copy()
        camera_image = adapter._camera_image()
        assert camera_image is not None
        before_rgb = camera_image.copy()
        before_cycles = adapter._control_cycles_used
        runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
        preview: dict[str, Any] | None = None
        poses: list[list[float]] = []
        for yaw, expected in [(-1.309, False), (1.8325926535897932, True)]:
            poses = [
                [x, y, z, yaw]
                for x, y, z in [
                    (-0.165, 0.163, 1),
                    (-0.165, 0.163, 0.831),
                    (-0.165, 0.163, 1.02),
                    (0.17, 0.1, 1.02),
                    (0.17, 0.1, 0.9),
                ]
            ]
            result = await runner.run(
                f"r = act('preview_motion', poses_xyzyaw={poses!r}, max_steps=200)\nprint(r['result']['preview']['ok'])",
                device_id="mujoco-panda-1",
                lease_id=lease.lease_id,
                run_id="preview",
            )
            preview = cast(dict[str, Any], result.receipts[0].result["preview"])
            assert preview["ok"] is expected
            assert preview["virtual_cycles"] <= 1000
            assert (
                preview["scope"]
                == "robot-only; excludes movable-object contacts and payload"
            )
            np.testing.assert_array_equal(env.sim.data.qpos, before_q)
            np.testing.assert_array_equal(env.sim.data.qvel, before_v)
            image_after = adapter._camera_image()
            assert image_after is not None
            np.testing.assert_array_equal(image_after, before_rgb)
            assert adapter._control_cycles_used == before_cycles
        from vibe.hardware_sim._motion_preview import preview_motion
        from vibe.hardware_sim.models import MotionPreviewParameters

        assert preview is not None
        request = MotionPreviewParameters.model_validate({"poses_xyzyaw": poses})
        # Corrupt only the live movable object's pose; the clone must not consume it.
        saved = env.sim.data.qpos.copy()
        env.sim.data.qpos[9:12] += [0.4, -0.3, 0.2]
        env.sim.forward()
        independent = cast(dict[str, Any], await preview_motion(adapter, request))
        assert independent["ok"] is True
        assert independent["virtual_cycles"] == preview["virtual_cycles"]
        for left, right in zip(independent["motions"], preview["motions"], strict=True):
            np.testing.assert_allclose(
                left["position_xyz"], right["position_xyz"], atol=1e-12
            )
        env.sim.data.qpos[:] = saved
        env.sim.forward()
    finally:
        await runtime.aclose()


@pytest.mark.parametrize(
    "changes",
    [
        {"poses_xyzyaw": [[0, 0, 1, 0]]},
        {"poses_xyzyaw": [[0, 0, 1, 0]] * 7},
        {"poses_xyzyaw": [[0, 0, 1, float("nan")]] * 2},
        {"poses_xyzyaw": [[float("inf"), 0, 1, 0]] * 2},
        {"max_steps": True},
        {"max_steps": 401},
        {"timeout_seconds": 61},
        {"tolerance_xyz": [1, 1, 1]},
    ],
)
def test_preview_rejects_unbounded_or_invalid_input(changes):
    from vibe.hardware_sim.models import MotionPreviewParameters

    values = {"poses_xyzyaw": [[0, 0, 1, 0]] * 2} | changes
    with pytest.raises(ValueError):
        MotionPreviewParameters.model_validate(values)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["time_limit", "cancelled", "step_limit"])
async def test_preview_shared_deadline_failure_and_cancel_close_clone(
    outcome, monkeypatch
):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from vibe.hardware_sim import _motion_preview as preview
    from vibe.hardware_sim.models import MotionPreviewParameters, TargetMoveReport

    clock = 0.0
    source = Mock(_posture_control="legacy")
    clone = Mock(_control_cycles_used=0)
    clone.aclose = AsyncMock()

    def setup(**kwargs):
        nonlocal clock
        clock = 31 if outcome == "time_limit" else 0

    async def move(request):
        if outcome == "cancelled":
            raise asyncio.CancelledError
        clone._control_cycles_used += 1
        return TargetMoveReport(
            reached=False,
            reason="step_limit",
            target_xyz=request.target_xyz,
            position_xyz=(0, 0, 1),
            error_xyz=(0, 0, 0),
            error_max_m=0,
            cycles=1,
            settled_cycles=0,
            elapsed_seconds=1,
        )

    clone._ensure_environment = setup
    clone._move_to = AsyncMock(side_effect=move)
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: clock))
    monkeypatch.setattr(preview, "_copy_robot", Mock())
    monkeypatch.setattr(
        "vibe.hardware_sim.adapter.RobosuiteSimulatorAdapter", Mock(return_value=clone)
    )
    call = preview.preview_motion(
        source, MotionPreviewParameters(poses_xyzyaw=[(0, 0, 1, 0)] * 2)
    )
    if outcome == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            await call
    else:
        result = await call
        assert result["ok"] is False
        assert result["reason"] == outcome
        assert result["failed_index"] == 0
        assert result["completed_waypoints"] == 0
    assert clone._move_to.await_count == (0 if outcome == "time_limit" else 1)
    clone.aclose.assert_awaited_once()
    source._move_to.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.timeout(30)
@pytest.mark.parametrize("task", ["NutAssemblySquare", "NutAssembly"])
async def test_preview_mcp_contract_failed_preview_does_not_dispatch_physical_action(
    tmp_path, task
):
    from pathlib import Path

    from vibe.core.hardware import MCPStdioDeviceAdapter
    from vibe.core.tools.mcp.pool import MCPConnectionPool

    pool = MCPConnectionPool()
    adapter = MCPStdioDeviceAdapter(
        adapter_id="robo-mujoco",
        command=[sys.executable, "-m", "vibe.hardware_sim.entrypoint"],
        pool=pool,
        env={
            **simulator_rendering_env(),
            "ROBO_SIM_HEADLESS": "1",
            "ROBO_SIM_TASK": task,
            "ROBO_SIM_SEED": "2812",
            "ROBO_SIM_GEOMETRY_LIBRARY": "off",
        },
        cwd=str(Path.cwd()),
        startup_timeout_sec=20,
        tool_timeout_sec=20,
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    try:
        manifest = (await runtime.discover())[0]
        assert "preview_motion" in str(manifest.model_dump())
        before = await runtime.connect("mujoco-panda-1", run_id="preview")
        lease = await runtime.acquire_lease(
            "mujoco-panda-1", owner="test", run_id="preview"
        )
        await runtime.arm("mujoco-panda-1", lease_id=lease.lease_id, run_id="preview")
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            "r = act('preview_motion', poses_xyzyaw=[[0,0,1,0],[0,0,1,0]],max_steps=1)\n"
            "if r['result']['preview']['ok']:\n    gripper_close()",
            device_id="mujoco-panda-1",
            lease_id=lease.lease_id,
            run_id="preview",
        )
        assert len(result.receipts) == 1
        assert result.receipts[0].status == "completed"
        preview = cast(dict[str, Any], result.receipts[0].result["preview"])
        assert preview["ok"] is False
        assert (
            result.snapshot.state["end_effector_position"]
            == before.state["end_effector_position"]
        )
    finally:
        await runtime.aclose()
        await pool.aclose()
