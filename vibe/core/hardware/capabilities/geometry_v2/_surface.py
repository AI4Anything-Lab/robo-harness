from __future__ import annotations

import math

from vibe.core.hardware.capabilities.geometry_v2.models import (
    ConditionalGeometry,
    GeometryAssumptions,
    SurfaceGeometryReport,
    VisibleSurface,
)

_MAX_POINTS = 128
_MIN_UNIQUE_POINTS = 20
_XYZ_DIMENSIONS = 3
_SURFACE_DIMENSIONS = 2


def _bounded_number(value: object, limit: float) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and abs(value) <= limit
        and math.isfinite(value)
    )


def surface_geometry(
    points: list[list[float]],
    *,
    support_z: float | None = None,
    known_height: float | None = None,
    top_observed: bool = False,
    resting_on_support: bool = False,
    tolerance_m: float = 0.003,
) -> SurfaceGeometryReport:
    """Summarize visible metric world-Z-up samples without completing hidden shape."""
    import numpy as np

    if not isinstance(points, list) or not 1 <= len(points) <= _MAX_POINTS:
        raise ValueError("points must contain 1..128 XYZ rows")
    if any(
        not isinstance(row, list)
        or len(row) != _XYZ_DIMENSIONS
        or any(not _bounded_number(value, 10) for value in row)
        for row in points
    ):
        raise ValueError("points must be finite metric XYZ numbers within +/-10 m")
    if type(top_observed) is not bool or type(resting_on_support) is not bool:
        raise ValueError("Observation/contact assertions must be booleans")
    if support_z is not None and not _bounded_number(support_z, 10):
        raise ValueError("support_z must be a finite meter value within +/-10 m")
    if known_height is not None and (
        not _bounded_number(known_height, 20) or known_height <= 0
    ):
        raise ValueError("known_height must be a positive world-Z extent <=20 m")
    if not _bounded_number(tolerance_m, 1) or tolerance_m <= 0:
        raise ValueError("tolerance_m must be a finite positive resolution <=1 m")
    if resting_on_support and support_z is None:
        raise ValueError("Contact prior requires support_z")
    pts = np.asarray(points, dtype=float)
    unique = np.unique(pts, axis=0)
    lo, hi = np.percentile(unique, [3, 97], axis=0)
    upper = unique[unique[:, 2] >= hi[2] - 0.2 * max(hi[2] - lo[2], 1e-4)]
    center = np.median(upper, axis=0)
    result = SurfaceGeometryReport(
        quality="usable_surface",
        observed=VisibleSurface(
            count=len(pts),
            unique_count=len(unique),
            z_min_m=float(unique[:, 2].min()),
            z_max_m=float(unique[:, 2].max()),
            z_p03_m=float(lo[2]),
            z_p97_m=float(hi[2]),
            span_xy_m=(float(hi[0] - lo[0]), float(hi[1] - lo[1])),
            upper_patch_median_xyz_m=(
                float(center[0]),
                float(center[1]),
                float(center[2]),
            ),
        ),
        assumptions=GeometryAssumptions(
            support_z_m=support_z,
            known_height_m=known_height,
            top_observed=top_observed,
            resting_on_support=resting_on_support,
            tolerance_m=tolerance_m,
        ),
    )
    spread = np.linalg.svd(unique - unique.mean(axis=0), compute_uv=False)
    if (
        len(spread) < _SURFACE_DIMENSIONS
        or spread[1] / math.sqrt(len(unique)) <= tolerance_m
    ):
        result.quality = "degenerate"
        result.issues.append("surface_not_resolved_at_tolerance")
        return result
    if len(unique) < _MIN_UNIQUE_POINTS:
        result.quality = "insufficient"
        result.issues.append("insufficient_unique_points")
        return result
    return _infer(result)


def _infer(result: SurfaceGeometryReport) -> SurfaceGeometryReport:
    prior = result.assumptions
    known_height = prior.known_height_m
    top_observed = prior.top_observed
    support_z = prior.support_z_m
    resting_on_support = prior.resting_on_support
    tolerance_m = prior.tolerance_m
    if support_z is not None and result.observed.z_min_m < support_z - tolerance_m:
        result.issues.append("visible_points_below_support")
    if (
        known_height is not None
        and result.observed.z_max_m - result.observed.z_min_m
        > known_height + tolerance_m
    ):
        result.issues.append("visible_extent_exceeds_height_prior")
    if result.issues:
        result.inferred.status = "inconsistent"
        return result
    if not top_observed:
        result.issues.append("top_not_confirmed")
        if known_height is None and not resting_on_support:
            result.issues.append("height_not_identifiable")
        return result
    height = known_height
    if height is None and resting_on_support and support_z is not None:
        height = result.observed.z_p97_m - support_z
        if height <= tolerance_m:
            result.issues.append("contact_height_unresolved_at_tolerance")
            return result
    if height is None:
        result.issues.append("height_not_identifiable")
        return result
    base = result.observed.z_p97_m - height
    if support_z is not None and base < support_z - tolerance_m:
        result.issues.append("inferred_base_below_support")
    if (
        resting_on_support
        and support_z is not None
        and abs(base - support_z) > tolerance_m
    ):
        result.issues.append("contact_prior_conflicts_with_height")
    if result.issues:
        result.inferred.status = "inconsistent"
        return result
    from_height = known_height is not None
    result.inferred = ConditionalGeometry(
        status="conditional",
        height_m=height,
        base_z_m=base,
        clearance_m=None if support_z is None else base - support_z,
        sources={
            "height_m": "known_vertical_height_prior"
            if from_height
            else "visible_z_p97_minus_assumed_contact",
            "base_z_m": "visible_z_p97_minus_height_prior"
            if from_height
            else "assumed_support_contact",
            **(
                {
                    "clearance_m": "conditional_base_minus_support"
                    if from_height
                    else "assumed_contact_not_measurement"
                }
                if support_z is not None
                else {}
            ),
        },
    )
    return result
