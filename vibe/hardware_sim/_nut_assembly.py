"""Public fixture / camera contract and private square-nut insertion grading."""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import math
from typing import Any

from vibe.core.hardware import (
    DeviceSnapshot,
    VerificationCheck,
    VerificationReport,
    VerificationStatus,
)
from vibe.hardware_sim._pickplace_all import region_cloud

NUT_REGION_DESCRIPTION = (
    "Read-only aligned RGB-D crop, no simulation cycles. First view robo_observe's "
    "512x512 RGB image, then select bbox_xyxy=[left,top,right,bottom] (exclusive "
    "right/bottom, top-left origin), passing its snapshot.sequence. Stale boxes "
    "are rejected. result.perception returns ok/count/points (max 128, meters, "
    "world-z-up), filtered only by the public tabletop workspace and depth. "
    "This is visible surface geometry, not semantic segmentation, a hole center "
    "or a guaranteed grasp. A crop can mix the nut, peg or fingers. Select the "
    "desired visible region and reobserve after motion. H1 resting_geometry "
    "estimates surface geometry; it does NOT find the nut hole."
)
NUT_CONTRACT = (
    "Native NutAssemblySquare: one brass square nut with a side handle, two fixed "
    "pegs. Assemble it onto the brass SQUARE peg. RGB-D camera is agentview; "
    "state.perception is camera metadata, not points. Use inspect_region from "
    "the current RGB image. No object poses, segmentation IDs or grasp truth are "
    "exposed. state.task_goal is the public fixed fixture and object CAD, not "
    "live object state. The nut hole center and gripper TCP differ when grasping "
    "a handle: estimate that offset from current visual geometry. Robot pose is "
    "proprioception. move_to supports top-down target_yaw_rad; failed moves abort "
    "the policy. Independent assemble_nut checks insertion, release, retreat "
    "and stability; reaching the target is not task success."
)
_STABLE_CYCLES = 20
_HOLE_HALF_WIDTH = 0.02275
_PEG_HALF_WIDTH = 0.016
_SEATED_MIN_Z = 0.825
_SEATED_MAX_Z = 0.845
_RETREAT_M = 0.06
_DRIFT_M = 0.002


def nut_goal() -> dict[str, Any]:
    """Robosuite 1.5.2 pegs_arena.xml / square-nut.xml fixed public dimensions."""
    return {
        "version": "square-nut-workcell-v1",
        "source": "public-fixed-workcell-and-object-CAD",
        "frame": "world-z-up",
        "units": "m",
        "table_z": 0.82,
        "workspace_xy": [[-0.225, 0.225], [-0.345, 0.345]],
        "target_peg": {
            "shape": "square",
            "center_xy": [0.23, 0.1],
            "top_z": 0.95,
            "width": 0.032,
            "yaw_rad": 0.0,
        },
        "nut_cad": {
            "hole_width": 0.0455,
            "ring_outer_width": 0.0875,
            "thickness": 0.02,
            "handle_center_in_nut_frame": [0.054, 0.0, 0.0],
            "handle_width": 0.03175,
            "note": "Local CAD only. Nut world position and orientation must come from vision.",
        },
        "verification": "assemble_nut",
    }


def nut_region_cloud(
    rgb: Any, depth: Any, intrinsics: Any, pose: Any, bbox: tuple[int, int, int, int]
) -> dict[str, Any]:
    result = region_cloud(
        rgb,
        depth,
        intrinsics,
        pose,
        bbox,
        workspace_min=(-0.3, -0.4, 0.823),
        workspace_max=(0.32, 0.4, 1.3),
    )
    result["version"] = "nut-table-rgbd-crop-v1"
    return result


class NutEvaluator:
    """Scorer-only geometric containment and pose stability; never actor input."""

    def __init__(self) -> None:
        self._poses: deque[tuple[float, ...]] = deque(maxlen=_STABLE_CYCLES)

    def reset(self) -> None:
        self._poses.clear()

    @staticmethod
    def _pose(env: Any) -> tuple[float, ...]:
        return tuple(
            float(v) for v in env.sim.data.get_joint_qpos(env.nuts[0].joints[0])
        )

    @staticmethod
    def _conditions(env: Any) -> dict[str, bool]:  # noqa: PLR0914
        import numpy as np

        official = bool(env._check_success())
        nut = env.nuts[0]
        body = env.obj_body_id[nut.name]
        center = np.asarray(env.sim.data.body_xpos[body])
        rotation = np.asarray(env.sim.data.body_xmat[body]).reshape(3, 3)
        peg = np.asarray(env.sim.data.body_xpos[env.peg1_body_id])
        # Intersect each vertical peg edge with BOTH faces of the 2cm-thick bore.
        # This checks containment through the nut, not merely its projected center.
        upright = rotation[2, 2] > math.cos(math.radians(5))
        contained = False
        if upright:
            corners = []
            for x in (-_PEG_HALF_WIDTH, _PEG_HALF_WIDTH):
                for y in (-_PEG_HALF_WIDTH, _PEG_HALF_WIDTH):
                    dx, dy = peg[0] + x - center[0], peg[1] + y - center[1]
                    for face_z in (-0.01, 0.01):
                        dz = (
                            face_z - dx * rotation[0, 2] - dy * rotation[1, 2]
                        ) / rotation[2, 2]
                        corners.append([dx, dy, dz])
            local = np.asarray(corners) @ rotation
            contained = bool(np.max(np.abs(local[:, :2])) < _HOLE_HALF_WIDTH)
        inserted = bool(
            upright and contained and _SEATED_MIN_Z < center[2] < _SEATED_MAX_Z
        )
        released = not env._check_grasp(gripper=env.robots[0].gripper, object_geoms=nut)
        ee = env.sim.data.site_xpos[env.robots[0].eef_site_id["right"]]
        return {
            "official_nut_assembly": official,
            "peg_inside_seated_hole": inserted,
            "released_and_retreated": bool(
                released and np.linalg.norm(ee - center) > _RETREAT_M
            ),
        }

    def observe(self, env: Any) -> None:
        if not all(self._conditions(env).values()):
            self.reset()
        else:
            self._poses.append(self._pose(env))

    def _settled(self, env: Any) -> bool:
        if len(self._poses) < _STABLE_CYCLES:
            return False
        poses = [*self._poses, self._pose(env)]
        for index, first in enumerate(poses):
            for other in poses[index + 1 :]:
                if math.dist(first[:3], other[:3]) > _DRIFT_M:
                    return False
                if abs(
                    sum(a * b for a, b in zip(first[3:], other[3:], strict=True))
                ) < math.cos(math.radians(2) / 2):
                    return False
        return True

    def verify(self, env: Any, snapshot: DeviceSnapshot) -> VerificationReport:
        checks = self._conditions(env)
        checks["stable_insertion"] = all(checks.values()) and self._settled(env)
        passed = all(checks.values())
        evidence_ids = [e.evidence_id for e in snapshot.evidence]
        expected = {
            "official_nut_assembly": "Native NutAssemblySquare success",
            "peg_inside_seated_hole": "Square peg corners inside bore, upright within 5 degrees, nut center 0.825<z<0.845 m",
            "released_and_retreated": "Not grasped; TCP more than 0.06 m from nut",
            "stable_insertion": "20 cycles, <=2 mm / 2 degree peak-to-peak pose drift; verification advances no cycles",
        }
        return VerificationReport(
            device_id=snapshot.device_id,
            criterion="assemble_nut",
            status=VerificationStatus.PASSED if passed else VerificationStatus.FAILED,
            observed_at=datetime.now(UTC),
            snapshot_sequence=snapshot.sequence,
            checks=[
                VerificationCheck(
                    name=name,
                    status=VerificationStatus.PASSED
                    if value
                    else VerificationStatus.FAILED,
                    observed=value,
                    expected=expected[name],
                    evidence_ids=evidence_ids,
                )
                for name, value in checks.items()
            ],
            summary="Square nut released and stably seated on square peg."
            if passed
            else "Nut insertion postconditions not satisfied.",
            evidence=snapshot.evidence,
            evidence_ids=evidence_ids,
        )
