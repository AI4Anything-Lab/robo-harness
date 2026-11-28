"""Four-object fixture, camera-only region extraction and private grading."""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
import math
from typing import Any, cast

from pydantic import JsonValue

from vibe.core.hardware import (
    DeviceSnapshot,
    VerificationCheck,
    VerificationReport,
    VerificationStatus,
)

OBJECT_NAMES = ("milk", "bread", "cereal", "can")
_STABLE_CYCLES = 20
_MIN_POINTS = 20
_MAX_POINTS = 128
_DEPTH_DIMENSIONS = 2
_MIN_DEPTH_M = 0.05
_MAX_DEPTH_M = 5.0
_SOURCE_MIN = (-0.08, -0.48, 0.835)
_SOURCE_MAX = (0.28, -0.02, 1.1)
_MAX_POSITION_DRIFT = 0.002
_MIN_QUATERNION_DOT = math.cos(math.radians(2) / 2)
_DESTINATIONS = ((0.0025, 0.1575), (0.1975, 0.1575), (0.0025, 0.4025), (0.1975, 0.4025))


def goals() -> dict[str, Any]:
    """Static native PickPlace fixture dimensions, not live object observations."""
    return {
        "version": "pickplace-four-workcell-v1",
        "source": "public-fixed-workcell-specification",
        "frame": "world-z-up",
        "units": "m",
        "source_bounds_xy": [[-0.095, 0.295], [-0.495, -0.005]],
        "floor_z": 0.82,
        "wall_top_z": 0.9,
        "destinations": {
            name: {"center_xy": list(xy)}
            for name, xy in zip(OBJECT_NAMES, _DESTINATIONS, strict=True)
        },
        "verification": "sort_objects",
    }


def region_cloud(  # noqa: PLR0914
    rgb: Any,
    depth: Any,
    intrinsics: Any,
    camera_to_world: Any,
    bbox: tuple[int, int, int, int],
    *,
    workspace_min: tuple[float, float, float] = _SOURCE_MIN,
    workspace_max: tuple[float, float, float] = _SOURCE_MAX,
) -> dict[str, Any]:
    """Unproject a model-selected RGB box; filter by public source-bin workspace.

    This is a visible-surface crop, NOT semantic segmentation or an object pose.
    No simulator IDs, object poses, contact state or task labels enter this API.
    """
    import numpy as np

    depth = np.asarray(depth)
    if depth.ndim != _DEPTH_DIMENSIONS or np.asarray(rgb).shape != (*depth.shape, 3):
        raise ValueError("RGB and depth must be aligned HxW images")
    height, width = depth.shape
    x0, y0, x1, y1 = bbox
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("bbox_xyxy must lie inside the current image")
    y, x = np.mgrid[y0:y1, x0:x1]
    z = depth[y, x].ravel()
    pixels = np.stack([x.ravel(), y.ravel(), np.ones(x.size)], axis=1)
    camera = (pixels @ np.linalg.inv(intrinsics).T) * z[:, None]
    pose = np.asarray(camera_to_world)
    points = camera @ pose[:3, :3].T + pose[:3, 3]
    valid = (
        np.isfinite(points).all(axis=1)
        & np.isfinite(z)
        & (z > _MIN_DEPTH_M)
        & (z < _MAX_DEPTH_M)
        & (points[:, 0] > workspace_min[0])
        & (points[:, 0] < workspace_max[0])
        & (points[:, 1] > workspace_min[1])
        & (points[:, 1] < workspace_max[1])
        & (points[:, 2] > workspace_min[2])
        & (points[:, 2] < workspace_max[2])
    )
    points = points[valid]
    count = len(points)
    points = points[np.linspace(0, count - 1, min(_MAX_POINTS, count), dtype=int)]
    return {
        "version": "source-bin-rgbd-crop-v1",
        "ok": len(points) >= _MIN_POINTS,
        "bbox_xyxy": list(bbox),
        "pixel_count": count,
        "count": len(points),
        "points": points.round(6).tolist(),
        "centroid": points.mean(axis=0).round(6).tolist() if count else None,
        "frame": "world-z-up",
        "units": "m",
    }


class SortingEvaluator:
    """Scorer-only per-object pose windows and first stable completion cycles."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._windows: dict[str, deque[tuple[float, ...]]] = {
            name: deque(maxlen=_STABLE_CYCLES) for name in OBJECT_NAMES
        }
        self._first: dict[str, int] = {}
        self._cycle = 0

    @staticmethod
    def _pose(env: Any, index: int) -> tuple[float, ...]:
        return tuple(
            float(v) for v in env.sim.data.get_joint_qpos(env.objects[index].joints[0])
        )

    @staticmethod
    def _released(env: Any, index: int) -> bool:
        # _check_success refreshes the native per-object bin + retreat predicate.
        return bool(env.objects_in_bins[index]) and not env._check_grasp(
            gripper=env.robots[0].gripper, object_geoms=env.objects[index]
        )

    def _settled(self, env: Any, index: int) -> bool:
        window = self._windows[OBJECT_NAMES[index]]
        if len(window) < _STABLE_CYCLES or not self._released(env, index):
            return False
        poses = [*window, self._pose(env, index)]
        for i, a in enumerate(poses):
            for b in poses[i + 1 :]:
                if math.dist(a[:3], b[:3]) > _MAX_POSITION_DRIFT:
                    return False
                if (
                    abs(sum(x * y for x, y in zip(a[3:], b[3:], strict=True)))
                    < _MIN_QUATERNION_DOT
                ):
                    return False
        return True

    def observe(self, env: Any) -> None:
        env._check_success()
        self._cycle += 1
        for i, name in enumerate(OBJECT_NAMES):
            if not self._released(env, i):
                self._windows[name].clear()
                continue
            self._windows[name].append(self._pose(env, i))
            if name not in self._first and self._settled(env, i):
                self._first[name] = self._cycle

    def verify(
        self, env: Any, snapshot: DeviceSnapshot, order: list[str] | None = None
    ) -> VerificationReport:
        if order is not None and (
            len(order) != len(OBJECT_NAMES) or set(order) != set(OBJECT_NAMES)
        ):
            raise ValueError(
                "order must contain milk, bread, cereal and can exactly once"
            )
        env._check_success()
        ids = [e.evidence_id for e in snapshot.evidence]
        checks = [
            VerificationCheck(
                name=f"{name}_released_and_settled",
                status=VerificationStatus.PASSED
                if self._settled(env, i)
                else VerificationStatus.FAILED,
                observed=self._settled(env, i),
                expected="Native assigned bin, not grasped, retreated, <=2mm/2deg drift over 20 cycles",
                evidence_ids=ids,
            )
            for i, name in enumerate(OBJECT_NAMES)
        ]
        actual_order = sorted(self._first, key=lambda name: self._first[name])
        ordered = order is None or (
            actual_order == order
            and all(
                self._first[a] < self._first[b]
                for a, b in zip(order[:-1], order[1:], strict=True)
            )
        )
        checks.append(
            VerificationCheck(
                name="placement_order",
                status=VerificationStatus.PASSED
                if ordered
                else VerificationStatus.FAILED,
                observed=cast(
                    JsonValue,
                    {"objects": actual_order, "first_stable_cycles": dict(self._first)},
                ),
                expected="Order not specified" if order is None else ", ".join(order),
                evidence_ids=ids,
            )
        )
        passed = all(c.status == VerificationStatus.PASSED for c in checks)
        return VerificationReport(
            device_id=snapshot.device_id,
            criterion="sort_objects",
            status=VerificationStatus.PASSED if passed else VerificationStatus.FAILED,
            observed_at=datetime.now(UTC),
            snapshot_sequence=snapshot.sequence,
            checks=checks,
            summary="All four objects released and stably sorted."
            if passed
            else "Four-object sorting postconditions not satisfied.",
            evidence=snapshot.evidence,
            evidence_ids=ids,
        )
