from __future__ import annotations

from typing import Any

PREPROCESSING_VERSION = "red-rgbd-v1"
MAX_POINTS = 128
_MIN_POINTS = 20
_DEPTH_DIMENSIONS = 2
_MIN_RED = 45
_MIN_DEPTH_M = 0.05
_MAX_DEPTH_M = 5.0
_MIN_NEAR_HAND_PIXELS = 4
_MAX_HAND_DISTANCE_M = 0.12
_RGB_CHANNELS = 3


def red_point_cloud(
    rgb: Any, depth_m: Any, intrinsics: Any, camera_to_world: Any
) -> dict[str, Any]:
    """Segment the largest red RGB component, then unproject its aligned metric depth.

    Inputs use top-left image origin; camera axes x right, y down, z forward.
    No object positions, geometry IDs or simulator segmentation enter this function.
    """
    import cv2
    import numpy as np

    colors = np.asarray(rgb, dtype=float)
    depth = np.asarray(depth_m).squeeze()
    if colors.shape != (*depth.shape, 3) or depth.ndim != _DEPTH_DIMENSIONS:
        raise ValueError("RGB and depth must be aligned HxW images")
    mask = (
        (colors[..., 0] > _MIN_RED)
        & (colors[..., 0] > 1.5 * colors[..., 1])
        & (colors[..., 0] > 1.5 * colors[..., 2])
        & np.isfinite(depth)
        & (depth > _MIN_DEPTH_M)
        & (depth < _MAX_DEPTH_M)
    ).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return {
            "version": PREPROCESSING_VERSION,
            "ok": False,
            "count": 0,
            "points": [],
            "centroid": None,
        }
    label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    rows, cols = np.where(labels == label)
    pixels = np.stack([cols, rows, np.ones_like(rows)], axis=1)
    camera = (pixels @ np.linalg.inv(intrinsics).T) * depth[rows, cols, None]
    pose = np.asarray(camera_to_world)
    points = camera @ pose[:3, :3].T + pose[:3, 3]
    selected = np.linspace(0, len(points) - 1, min(MAX_POINTS, len(points)), dtype=int)
    points = points[selected]
    return {
        "version": PREPROCESSING_VERSION,
        "ok": len(points) >= _MIN_POINTS,
        "count": len(points),
        "pixel_count": len(rows),
        "points": points.round(6).tolist(),
        "centroid": points.mean(axis=0).round(6).tolist(),
        "frame": "world-z-up",
        "units": "m",
    }


def green_point_cloud(
    rgb: Any, depth_m: Any, intrinsics: Any, camera_to_world: Any
) -> dict[str, Any]:
    """Same camera-only pipeline and bounds, with green as the dominant channel."""
    import numpy as np

    result = red_point_cloud(
        np.asarray(rgb)[..., [1, 0, 2]], depth_m, intrinsics, camera_to_world
    )
    result["version"] = "green-rgbd-v1"
    return result


def color_point_near_hand(
    rgb: Any,
    depth_m: Any,
    intrinsics: Any,
    camera_to_world: Any,
    hand: tuple[float, float, float],
    color: str,
) -> tuple[float, float, float] | None:
    """Measure a partially occluded colored object near the observed tool.

    This deliberately has a lower pixel threshold than workspace planning and
    is only suitable for confirming a grasp near the gripper. It never uses
    simulator object poses, segmentation IDs, or contact state.
    """
    import cv2
    import numpy as np

    depth = np.asarray(depth_m).squeeze()
    if (
        np.asarray(rgb).shape != (*depth.shape, _RGB_CHANNELS)
        or depth.ndim != _DEPTH_DIMENSIONS
    ):
        raise ValueError("RGB and depth must be aligned HxW images")
    origin = np.asarray(hand, dtype=float)
    mask = _near_hand_color_mask(rgb, depth, color)
    candidates = _near_hand_components(
        cv2, np, mask, depth, intrinsics, camera_to_world, origin
    )
    if not candidates:
        return None
    distance, point = min(candidates, key=lambda item: item[0])
    return point if distance <= _MAX_HAND_DISTANCE_M else None


def _near_hand_color_mask(rgb: Any, depth: Any, color: str) -> Any:
    import numpy as np

    if color == "red":
        primary, secondary = 0, 1
    elif color == "green":
        primary, secondary = 1, 0
    else:
        raise ValueError(f"Unsupported color: {color}")
    channel = np.asarray(rgb, dtype=float)
    return (
        (channel[..., primary] > _MIN_RED)
        & (channel[..., primary] > 1.5 * channel[..., secondary])
        & (channel[..., primary] > 1.5 * channel[..., 2])
        & np.isfinite(depth)
        & (depth > _MIN_DEPTH_M)
        & (depth < _MAX_DEPTH_M)
    ).astype(np.uint8)


def _near_hand_components(
    cv2: Any,
    np: Any,
    mask: Any,
    depth: Any,
    intrinsics: Any,
    camera_to_world: Any,
    origin: Any,
) -> list[tuple[float, tuple[float, float, float]]]:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    pose = np.asarray(camera_to_world)
    inverse = np.linalg.inv(intrinsics)
    candidates: list[tuple[float, tuple[float, float, float]]] = []
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] < _MIN_NEAR_HAND_PIXELS:
            continue
        rows, cols = np.where(labels == label)
        pixels = np.stack([cols, rows, np.ones_like(rows)], axis=1)
        camera = (pixels @ inverse.T) * depth[rows, cols, None]
        world = camera @ pose[:3, :3].T + pose[:3, 3]
        median = np.median(world, axis=0)
        point = (float(median[0]), float(median[1]), float(median[2]))
        distance = float(np.linalg.norm(np.asarray(point) - origin))
        candidates.append((distance, point))
    return candidates


__all__ = [
    "PREPROCESSING_VERSION",
    "color_point_near_hand",
    "green_point_cloud",
    "metric_camera",
    "red_point_cloud",
]


def metric_camera(simulation: Any, camera: str, raw_depth: Any) -> tuple[Any, Any, Any]:
    """MuJoCo OpenGL depth -> optical Z meters and OpenCV camera-to-world pose.

    Uses camera calibration only. Equivalent to Robosuite camera_utils without
    importing its unrelated HDF5 and demonstration playback dependencies.
    """
    import numpy as np

    depth = np.asarray(raw_depth).squeeze()
    if not np.isfinite(depth).all() or np.any(depth < 0) or np.any(depth > 1):
        raise ValueError("MuJoCo depth must be finite and normalized")
    model = simulation.model
    index = model.camera_name2id(camera)
    near = model.vis.map.znear * model.stat.extent
    far = model.vis.map.zfar * model.stat.extent
    metric = near / (1 - depth * (1 - near / far))
    height, width = metric.shape
    focal = 0.5 * height / np.tan(model.cam_fovy[index] * np.pi / 360)
    intrinsic = np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]])
    pose = np.eye(4)
    pose[:3, :3] = simulation.data.cam_xmat[index].reshape(3, 3) @ np.diag([1, -1, -1])
    pose[:3, 3] = simulation.data.cam_xpos[index]
    return metric, intrinsic, pose
