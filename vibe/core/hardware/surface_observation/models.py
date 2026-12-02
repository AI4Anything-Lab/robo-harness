from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class LocalPlane(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    normal_xyz: tuple[float, float, float]
    offset_m: float
    centroid_xyz: tuple[float, float, float]
    inliers: int
    inlier_fraction: float
    residual_rms_m: float
    residual_max_m: float
    second_axis_rms_m: float


class SurfacePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    status: Literal["measured", "insufficient", "degenerate", "mixed_or_nonplanar"]
    sample_count: int
    unique_count: int
    plane: LocalPlane | None = None


class SurfaceMeasurement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    version: Literal["local-surface-v1"] = "local-surface-v1"
    frame: Literal["world-z-up"] = "world-z-up"
    units: Literal["m"] = "m"
    surface: SurfacePatch
    reference: SurfacePatch | None = None
    relative_height_m: float | None = None
    relative_at_xyz: tuple[float, float, float] | None = None
    relative_height_reason: Literal[
        "no_reference",
        "surface_unmeasured",
        "reference_unmeasured",
        "reference_not_horizontal",
        "conditional_reference_extension",
    ] = "no_reference"
    reference_plane_continuation_assumed: bool = False
    complete_top: Literal["unknown"] = "unknown"
    support_contact: Literal["unknown"] = "unknown"
    single_object: Literal["unverified"] = "unverified"
    normal_convention: Literal["positive-z-else-positive-largest-component"] = (
        "positive-z-else-positive-largest-component"
    )
