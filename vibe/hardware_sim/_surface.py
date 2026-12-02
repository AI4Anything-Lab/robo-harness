"""Read-only calibrated surface measurement, independent of task/object labels."""

from __future__ import annotations

import hashlib
from typing import Any

from vibe.core.hardware.surface_observation import measure_surface
from vibe.hardware_sim.models import (
    PixelBox,
    SurfaceFrameEvidence,
    SurfaceInspectionResult,
    SurfaceInspectParameters,
    SurfaceRegionSamples,
)

DESCRIPTION = (
    "Read-only local surface measurement from aligned RGB-D; zero simulation cycles. "
    "Available independently of H1. View robo_observe's RGB first; pass current "
    "snapshot.sequence and bbox_xyxy=[left,top,right,bottom] (exclusive right/bottom, "
    "top-left pixels). Optionally give reference_bbox_xyxy for a separate reference "
    "surface in the SAME frame. Table pixels are retained: no object/workspace mask. "
    "Select a small visible flat patch; without a dominant resolved plane, return unknown. "
    "Read receipt['result']['surface']: measurement.surface.status/plane, optional "
    "measurement.reference, relative_height_m/reason, and source/region evidence. "
    "Plane includes normal_xyz (Z-oriented sign convention), offset_m for n dot p+d=0, "
    "centroid_xyz of sampled inliers, coverage and residuals. Relative height is "
    "vertical distance at the query sample centroid to a continued near-horizontal "
    "reference plane; continuation is an assumption, not observed hidden support. "
    "Neither centroid nor plane is a grasp target, object height, full top, contact "
    "or task success. Coplanar mixed objects/holes can pass; single_object is unverified. "
    "Surface queries preserve snapshot.sequence and the source frame: reuse the same "
    "observed sequence for multiple regions, even across policies. Reobserve after "
    "other commands or device state changes; stale boxes reject. Source records "
    "physical simulation time and frame ID; sequence alone is not physical time. "
    "Uses the usual lease/arm-checked command channel and command counting."
)
_MAX_POINTS = 128
_MIN_DEPTH_M = 0.05
_MAX_DEPTH_M = 5.0
_MAX_WORLD_M = 10


def array_digest(*arrays: Any) -> str:
    import numpy as np

    digest = hashlib.sha256()
    for array in arrays:
        a = np.ascontiguousarray(array)
        digest.update(str((a.shape, str(a.dtype))).encode())
        digest.update(a.tobytes())
    return digest.hexdigest()


def frame_evidence(  # noqa: PLR0913
    *,
    rgb: Any,
    depth: Any,
    intrinsics: Any,
    pose: Any,
    epoch: str,
    camera: str,
    sequence: int,
    simulation_time_s: float,
    control_cycles_used: int,
    reported_at: str,
    rgbd_uri: str | None,
) -> SurfaceFrameEvidence:
    calibration = array_digest(intrinsics, pose)
    rgbd = array_digest(rgb, depth)
    identity = f"{epoch}:{simulation_time_s.hex()}:{calibration}:{rgbd}"
    return SurfaceFrameEvidence(
        frame_id=hashlib.sha256(identity.encode()).hexdigest(),
        sequence=sequence,
        simulation_time_s=simulation_time_s,
        control_cycles_used=control_cycles_used,
        reported_at=reported_at,
        camera=camera,
        image_size_wh=(depth.shape[1], depth.shape[0]),
        calibration_sha256=calibration,
        rgbd_sha256=rgbd,
        intrinsics=intrinsics.tolist(),
        camera_to_world=pose.tolist(),
        rgbd_uri=rgbd_uri,
    )


def _sample(
    depth: Any, intrinsics: Any, pose: Any, bbox: PixelBox
) -> tuple[list[list[float]], SurfaceRegionSamples]:
    import numpy as np

    height, width = depth.shape
    x0, y0, x1, y1 = bbox
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("bbox_xyxy must lie inside the current image")
    y, x = np.mgrid[y0:y1, x0:x1]
    z = depth[y, x].ravel()
    pixels = np.stack([x.ravel(), y.ravel(), np.ones(x.size)], axis=1)
    points = (pixels @ np.linalg.inv(intrinsics).T) * z[:, None]
    points = points @ pose[:3, :3].T + pose[:3, 3]
    valid = (
        np.isfinite(points).all(axis=1)
        & np.isfinite(z)
        & (z > _MIN_DEPTH_M)
        & (z < _MAX_DEPTH_M)
        & (np.abs(points) <= _MAX_WORLD_M).all(axis=1)
    )
    points = points[valid]
    count = len(points)
    indices = np.linspace(0, count - 1, min(_MAX_POINTS, count), dtype=int)
    points = points[indices]
    return points.tolist(), SurfaceRegionSamples(
        bbox_xyxy=bbox,
        pixel_count=x.size,
        valid_pixel_count=count,
        sampled_count=len(points),
    )


def inspect_frame(
    frame: tuple[Any, Any, Any],
    source: SurfaceFrameEvidence,
    request: SurfaceInspectParameters,
) -> SurfaceInspectionResult:
    depth, intrinsics, pose = frame
    points, region = _sample(depth, intrinsics, pose, request.bbox_xyxy)
    reference_points = None
    reference_region = None
    if request.reference_bbox_xyxy is not None:
        reference_points, reference_region = _sample(
            depth, intrinsics, pose, request.reference_bbox_xyxy
        )
    return SurfaceInspectionResult(
        measurement=measure_surface(points, reference_points=reference_points),
        source=source,
        region=region,
        reference_region=reference_region,
    )
