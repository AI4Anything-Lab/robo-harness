"""Bounded robot-only trajectory preview using the same simulator controller."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any

from pydantic import JsonValue

from vibe.hardware_sim.models import MotionPreviewParameters, TargetMoveParameters

if TYPE_CHECKING:
    from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter


DESCRIPTION = (
    "Read-only robot motion rehearsal; no movement of the connected device. "
    "Before grasping, test the proposed approach, grasp, lift and transfer poses "
    "with act('preview_motion', poses_xyzyaw=[[x,y,z,yaw],...]). "
    "2-6 world-meter/radian poses; max_steps per pose defaults to 200; "
    "one shared timeout_seconds defaults to 30. Uses the same controller and "
    "robot joint state, static fixtures, but NO live movable-object poses or "
    "object contacts/payload. Parallel-jaw yaw and yaw+pi describe the same "
    "closing axis but different robot postures: preview alternatives before "
    "closing the gripper; keep all yaws within [-pi,pi]. "
    "result.preview has ok, completed_waypoints, failed_index, reason, "
    "virtual_cycles and bounded motion reports. If false, revise the path/angle "
    "before executing; do not increase tolerances to hide failure. If true, "
    "execute the selected poses through normal move_to, still check every "
    "receipt, observe the actual grasp, and independently verify the task. "
    "This is not object collision checking or a success guarantee. Reobserve "
    "after preview before using an image sequence for inspect_region."
)


def _copy_robot(source: Any, target: Any) -> None:
    """Copy proprioception only; never copy live nonrobot qpos or contacts."""
    a, b = source.robots[0], target.robots[0]
    for suffix, field in [("pos", "qpos"), ("vel", "qvel")]:
        left = list(getattr(a, f"_ref_joint_{suffix}_indexes")) + list(
            getattr(a, f"_ref_gripper_joint_{suffix}_indexes")["right"]
        )
        right = list(getattr(b, f"_ref_joint_{suffix}_indexes")) + list(
            getattr(b, f"_ref_gripper_joint_{suffix}_indexes")["right"]
        )
        getattr(target.sim.data, field)[right] = getattr(source.sim.data, field)[left]
    # All free bodies are movable scene objects in this fixed-base Panda model.
    model = target.sim.model
    roots = {
        int(model.body_rootid[model.jnt_bodyid[i]])
        for i in range(model.njnt)
        if model.jnt_type[i] == 0  # MuJoCo mjJNT_FREE
    }
    for i in range(model.ngeom):
        if int(model.body_rootid[model.geom_bodyid[i]]) in roots:
            model.geom_contype[i] = 0
            model.geom_conaffinity[i] = 0
    target.sim.forward()
    controller = b.composite_controller.part_controllers["right"]
    controller.initial_joint = a.composite_controller.part_controllers[
        "right"
    ].initial_joint.copy()
    controller.update(force=True)
    controller.reset_goal()


async def preview_motion(
    source: RobosuiteSimulatorAdapter, request: MotionPreviewParameters
) -> dict[str, JsonValue]:
    from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter

    start = time.monotonic()
    deadline = start + request.timeout_seconds
    motions: list[JsonValue] = []
    completed = 0
    reason = "time_limit"
    clone = RobosuiteSimulatorAdapter(
        task="NutAssemblySquare",
        seed=0,
        observation_mode="rgbd",
        geometry_library="off",
        show_viewer=False,
        posture_control=source._posture_control,
        max_control_cycles=len(request.poses_xyzyaw) * request.max_steps,
    )
    try:
        await asyncio.sleep(0)
        if time.monotonic() < deadline:
            clone._ensure_environment(camera_enabled=False)
            environment = clone._require_environment()
            _copy_robot(source._require_environment(), environment)
            clone._observation = environment._get_observations(force_update=True)
            for x, y, z, yaw in request.poses_xyzyaw:
                await asyncio.sleep(0)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    reason = "time_limit"
                    break
                motion = await clone._move_to(
                    TargetMoveParameters(
                        target_xyz=(x, y, z),
                        target_yaw_rad=yaw,
                        max_steps=request.max_steps,
                        timeout_seconds=remaining,
                    )
                )
                motions.append(motion.model_dump(mode="json"))
                reason = motion.reason
                if not motion.reached:
                    break
                completed += 1
        return {
            "ok": completed == len(request.poses_xyzyaw),
            "scope": "robot-only; excludes movable-object contacts and payload",
            "completed_waypoints": completed,
            "failed_index": completed
            if completed < len(request.poses_xyzyaw)
            else None,
            "reason": reason,
            "virtual_cycles": clone._control_cycles_used,
            "elapsed_seconds": time.monotonic() - start,
            "motions": motions,
        }
    finally:
        await clone.aclose()
