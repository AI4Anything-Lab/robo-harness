from __future__ import annotations

import math
from typing import Any

from vibe.core.hardware.surface_observation.models import (
    LocalPlane,
    SurfaceMeasurement,
    SurfacePatch,
)

_DIMENSIONS = 3
_MAX_POINTS = 128
_MIN_POINTS = 12
_COORDINATE_BOUND_M = 10
_RESIDUAL_M = 0.0015
_SPREAD_M = 0.003
_MIN_COVERAGE = 0.8
_REFERENCE_MAX_TILT_DEG = 15
_NORMAL_EPS = 1e-12
_TRIANGLE_EPS = 1e-10


def _validate(points: list[list[float]]) -> None:
    if not isinstance(points, list) or len(points) > _MAX_POINTS:
        raise ValueError("Expected a list of at most 128 XYZ samples")
    for row in points:
        if not isinstance(row, list) or len(row) != _DIMENSIONS:
            raise ValueError("Each sample must contain exactly three coordinates")
        for v in row:
            if (
                isinstance(v, bool)
                or not isinstance(v, int | float)
                or abs(v) > _COORDINATE_BOUND_M
                or not math.isfinite(v)
            ):
                raise ValueError("Coordinates must be finite meters within +/-10m")


def _fit(p: Any, total: int) -> LocalPlane | None:
    import numpy as np

    center = p.mean(axis=0)
    _, singular, vt = np.linalg.svd(p - center, full_matrices=False)
    spread = float(singular[1] / np.sqrt(len(p)))
    if spread < _SPREAD_M:
        return None
    normal = vt[-1]
    sign_axis = 2 if abs(normal[2]) > _NORMAL_EPS else int(np.argmax(np.abs(normal)))
    if normal[sign_axis] < 0:
        normal = -normal
    residual = np.abs((p - center) @ normal)
    if float(residual.max()) > _RESIDUAL_M:
        return None
    return LocalPlane(
        normal_xyz=tuple(normal.tolist()),
        offset_m=-float(center @ normal),
        centroid_xyz=tuple(center.tolist()),
        inliers=len(p),
        inlier_fraction=len(p) / total,
        residual_rms_m=float(np.sqrt(np.mean(residual**2))),
        residual_max_m=float(residual.max()),
        second_axis_rms_m=spread,
    )


def _patch(points: list[list[float]]) -> SurfacePatch:
    import numpy as np

    _validate(points)
    p = np.unique(np.asarray(points, dtype=float).reshape(-1, _DIMENSIONS), axis=0)
    if len(p) < _MIN_POINTS:
        return SurfacePatch(
            status="insufficient", sample_count=len(points), unique_count=len(p)
        )
    singular = np.linalg.svd(p - p.mean(axis=0), compute_uv=False)
    if singular[1] / np.sqrt(len(p)) < _SPREAD_M:
        return SurfacePatch(
            status="degenerate", sample_count=len(points), unique_count=len(p)
        )
    best = _fit(p, len(p))
    if best is None:
        rng = np.random.default_rng(2901)
        for _ in range(256):
            a, b, c = p[rng.choice(len(p), 3, replace=False)]
            n = np.cross(b - a, c - a)
            norm = float(np.linalg.norm(n))
            if norm < _TRIANGLE_EPS:
                continue
            inliers = p[np.abs((p - a) @ (n / norm)) <= _RESIDUAL_M]
            if len(inliers) < max(_MIN_POINTS, math.ceil(len(p) * _MIN_COVERAGE)):
                continue
            plane = _fit(inliers, len(p))
            if plane is not None and (
                best is None
                or (plane.inliers, -plane.residual_rms_m)
                > (best.inliers, -best.residual_rms_m)
            ):
                best = plane
    return SurfacePatch(
        status="measured" if best is not None else "mixed_or_nonplanar",
        plane=best,
        sample_count=len(points),
        unique_count=len(p),
    )


def measure_surface(
    points: list[list[float]], *, reference_points: list[list[float]] | None = None
) -> SurfaceMeasurement:
    """Measure local visible geometry without object identity or contact priors.

    Relative height is vertical distance at the query patch's sample centroid to
    the continued near-horizontal reference plane, not a measured hidden bottom.
    Neither centroid nor plane membership guarantees an occupied grasp location.
    """
    surface = _patch(points)
    reference = _patch(reference_points) if reference_points is not None else None
    result = SurfaceMeasurement(surface=surface, reference=reference)
    if reference is None:
        return result
    if surface.plane is None:
        return result.model_copy(
            update={"relative_height_reason": "surface_unmeasured"}
        )
    if reference.plane is None:
        return result.model_copy(
            update={"relative_height_reason": "reference_unmeasured"}
        )
    nx, ny, nz = reference.plane.normal_xyz
    if nz < math.cos(math.radians(_REFERENCE_MAX_TILT_DEG)):
        return result.model_copy(
            update={"relative_height_reason": "reference_not_horizontal"}
        )
    x, y, z = surface.plane.centroid_xyz
    reference_z = -(nx * x + ny * y + reference.plane.offset_m) / nz
    return result.model_copy(
        update={
            "relative_height_m": z - reference_z,
            "relative_at_xyz": (x, y, z),
            "relative_height_reason": "conditional_reference_extension",
            "reference_plane_continuation_assumed": True,
        }
    )
