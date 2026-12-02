from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class VisibleSurface(BaseModel):
    """Statistics of the supplied samples, not full object dimensions/centroid."""

    count: int
    unique_count: int
    z_min_m: float
    z_max_m: float
    z_p03_m: float
    z_p97_m: float
    span_xy_m: tuple[float, float]
    upper_patch_median_xyz_m: tuple[float, float, float]


class GeometryAssumptions(BaseModel):
    single_object_required: bool = True
    top_observed: bool = False
    resting_on_support: bool = False
    known_height_m: float | None = None
    support_z_m: float | None = None
    tolerance_m: float = 0.003


class ConditionalGeometry(BaseModel):
    status: Literal["unknown", "conditional", "inconsistent"] = "unknown"
    height_m: float | None = None
    base_z_m: float | None = None
    clearance_m: float | None = None
    sources: dict[str, str] = Field(default_factory=dict)


class SurfaceGeometryReport(BaseModel):
    version: Literal["geometry-v2-candidate1"] = "geometry-v2-candidate1"
    frame: Literal["world-z-up"] = "world-z-up"
    units: Literal["m"] = "m"
    quality: Literal["usable_surface", "insufficient", "degenerate"]
    observed: VisibleSurface
    assumptions: GeometryAssumptions
    inferred: ConditionalGeometry = Field(default_factory=ConditionalGeometry)
    issues: list[str] = Field(default_factory=list)
