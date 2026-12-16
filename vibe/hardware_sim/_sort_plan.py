"""Live PickPlace plans use only calibrated depth and the public workcell layout."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from math import pi, radians
from typing import Any

from vibe.hardware_sim._live_plan import Item, Plan, Point, Step, move
from vibe.hardware_sim._pickplace_all import goals

# Approximate visible height bands for the four upright packages on this fixture.
_BANDS: dict[Item, tuple[float, float, float]] = {
    "can": (0.897, 0.906, 0.035),
    "bread": (0.864, 0.872, 0.023),
    "milk": (0.943, 0.973, 0.036),
    "cereal": (0.969, 0.981, 0.036),
}
_MIN_POINTS = 24
_LONG_SIDE = 0.065
_BOUNDS = (-0.075, 0.275, -0.475, -0.025)
_TALL = 0.88
_NEAR = 0.018
_CLEARANCE_RADIUS = 0.09
_LARGE = (_LONG_SIDE, 0.128, 0.016, 0.046)
_SMALL = (0.024, _LONG_SIDE, 0.014, 0.058)


@dataclass(frozen=True)
class Pick:
    position: Point
    yaw: float | None


def _surface(item: Item, depth: Any, k: Any, pose: Any) -> tuple[Any, Any]:
    import cv2
    import numpy as np

    lo, hi, _ = _BANDS[item]
    y, x = np.nonzero(np.isfinite(depth) & (depth > 0))
    rays = np.stack((x, y, np.ones(x.size)), axis=1) @ np.linalg.inv(k).T
    xyz = (rays * depth[y, x, None]) @ pose[:3, :3].T + pose[:3, 3]
    keep = (
        (xyz[:, 0] > _BOUNDS[0])
        & (xyz[:, 0] < _BOUNDS[1])
        & (xyz[:, 1] > _BOUNDS[2])
        & (xyz[:, 1] < _BOUNDS[3])
    )
    pts = xyz[keep & (xyz[:, 2] >= lo) & (xyz[:, 2] <= hi)]
    if item == "bread":
        # Remove vertical faces by rejecting cells with higher returns nearby.
        tall = xyz[keep & (xyz[:, 2] > _TALL)]
        wall = np.zeros((500, 400), np.uint8)
        cells = np.rint(tall[:, :2] * 1000 + [100, 500]).astype(int)
        wall[cells[:, 1], cells[:, 0]] = 255
        cells = np.rint(pts[:, :2] * 1000 + [100, 500]).astype(int)
        pts = pts[
            cv2.dilate(wall, np.ones((9, 9), np.uint8))[cells[:, 1], cells[:, 0]] == 0
        ]
    return xyz[keep], pts


def _clusters(pts: Any) -> Iterator[Any]:
    import cv2
    import numpy as np

    grid = np.zeros((500, 400), np.uint8)
    ij = np.rint(pts[:, :2] * 1000 + [100, 500]).astype(int)
    grid[ij[:, 1], ij[:, 0]] = 255
    count, labels = cv2.connectedComponents(cv2.dilate(grid, np.ones((6, 6), np.uint8)))
    for group in range(1, count):
        cloud = pts[labels[ij[:, 1], ij[:, 0]] == group]
        if len(cloud) < _MIN_POINTS:
            continue
        yield cloud


def _angle(item: Item, w: float, h: float, angle: float, nearby: Any) -> float | None:
    import numpy as np

    if item == "can":
        return None
    yaw = (radians(angle) + (pi / 2 if w > h else 0)) % pi
    if item == "cereal":
        return yaw
    choices = (yaw, (yaw + pi / 2) % pi)
    # Either edge works for a square carton. Prefer clearance from adjacent
    # packaging at the two open fingertips, then a neutral wrist.
    if item == "bread" and len(nearby):

        def clearance(a: float) -> float:
            direction = np.array([np.cos(a), np.sin(a)]) * 0.05
            return float(
                min(
                    np.linalg.norm(nearby - sign * direction, axis=1).min()
                    for sign in (-1, 1)
                )
            )

        return max(choices, key=clearance)
    return min(choices, key=lambda a: abs(a - pi / 2))


def _matches(item: Item, w: float, h: float) -> bool:
    short, long = sorted([w, h])
    a, b, c, d = _LARGE if item == "cereal" else _SMALL
    return a < long < b and c < short < d


def locate(item: Item, depth: Any, k: Any, pose: Any) -> Pick:
    """Find a single upright package from calibrated visible surfaces."""
    import cv2
    import numpy as np

    xyz, pts = _surface(item, depth, k, pose)
    _, hi, inset = _BANDS[item]
    picks = []
    for cloud in _clusters(pts):
        (cx, cy), (w, h), angle = cv2.minAreaRect(cloud[:, :2].astype("float32"))
        if not _matches(item, w, h):
            continue
        taller = xyz[xyz[:, 2] > hi + 0.002, :2] - [cx, cy]
        if item != "bread" and np.any(np.all(np.abs(taller) < _NEAR, axis=1)):
            continue
        yaw = _angle(
            item,
            w,
            h,
            angle,
            taller[np.linalg.norm(taller, axis=1) < _CLEARANCE_RADIUS],
        )
        picks.append(
            Pick((float(cx), float(cy), float(np.max(cloud[:, 2])) - inset), yaw)
        )
    if len(picks) != 1:
        raise ValueError(
            f"Cannot isolate {item} in RGB-D. Check the source bin or reset."
        )
    return picks[0]


def sort_plan(item: Item, pick: Pick) -> Plan:
    x, y, z = pick.position
    gx, gy = goals()["destinations"][item]["center_xy"]
    high = 1.115 if item == "cereal" else 1.085
    drop = (gx, gy, z + 0.026)
    above = (x, y, high)
    over = (gx, gy, high)

    def transit(phase: str, p: Point, settle: int = 5) -> Step:
        yaw = pick.yaw
        if phase in {"transfer", "lower", "retreat"} and item != "can":
            yaw = 2.2
        step = move(phase, p, yaw, tight=True, settle=settle)
        step.parameters["max_steps"] = 160
        return step

    return Plan(
        "sort",
        pick.position,
        drop,
        [
            Step("open", "gripper_open", {}),
            transit("approach", above),
            transit("descend", pick.position),
            Step("grasp", "gripper_close", {}),
            transit("lift", above),
            transit("transfer", over),
            transit("lower", drop),
            Step("release", "gripper_open", {}),
            transit("retreat", over, 20),
        ],
    )
