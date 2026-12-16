from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from vibe.core.hardware.surface_observation.models import SurfaceMeasurement

Coordinate = Annotated[float, Field(ge=-2, le=2, allow_inf_nan=False)]
Tolerance = Annotated[float, Field(ge=0.0001, le=0.05, allow_inf_nan=False)]
SimulatorTask = Literal[
    "Lift", "Stack", "PickPlace", "PickPlaceAll", "NutAssemblySquare", "NutAssembly"
]
MotionReason = Literal[
    "reached", "step_limit", "time_limit", "cycle_budget", "cancelled", "error"
]


class TargetMoveParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    target_xyz: tuple[Coordinate, Coordinate, Coordinate]
    target_yaw_rad: float | None = Field(
        default=None, ge=-math.pi, le=math.pi, allow_inf_nan=False
    )
    tolerance_orientation_rad: float = Field(
        default=0.05, ge=0.001, le=0.2, allow_inf_nan=False
    )
    tolerance_xyz: tuple[Tolerance, Tolerance, Tolerance] = (0.006, 0.006, 0.008)
    max_steps: int = Field(default=72, ge=1, le=400, strict=True)
    timeout_seconds: float = Field(default=30, gt=0, le=120, allow_inf_nan=False)
    settle_steps: int = Field(default=20, ge=1, le=20, strict=True)


class TargetMoveReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reached: bool
    reason: MotionReason
    target_xyz: tuple[float, float, float]
    position_xyz: tuple[float, float, float]
    error_xyz: tuple[float, float, float]
    error_max_m: float
    cycles: int
    settled_cycles: int
    elapsed_seconds: float
    trace_uri: str | None = None
    target_yaw_rad: float | None = None
    orientation_error_rad: float | None = None
    posture_reference_used: bool = False


class SceneInitializationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: Literal["nut-settle-v1"] = "nut-settle-v1"
    reason: Literal["settled", "time_limit", "cycle_limit"]
    cycles: int
    simulated_seconds: float
    elapsed_seconds: float


class RegionInspectParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bbox_xyxy: tuple[
        Annotated[int, Field(ge=0, le=512, strict=True)],
        Annotated[int, Field(ge=0, le=512, strict=True)],
        Annotated[int, Field(ge=0, le=512, strict=True)],
        Annotated[int, Field(ge=0, le=512, strict=True)],
    ]
    sequence: int = Field(ge=0, strict=True)


PixelBox = tuple[
    Annotated[int, Field(ge=0, le=512, strict=True)],
    Annotated[int, Field(ge=0, le=512, strict=True)],
    Annotated[int, Field(ge=0, le=512, strict=True)],
    Annotated[int, Field(ge=0, le=512, strict=True)],
]


class SurfaceInspectParameters(RegionInspectParameters):
    reference_bbox_xyxy: PixelBox | None = None


class SurfaceFrameEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    frame_id: str
    sequence: int
    simulation_time_s: float
    control_cycles_used: int
    reported_at: str
    camera: str
    image_size_wh: tuple[int, int]
    image_origin: Literal["top-left"] = "top-left"
    depth_convention: Literal["optical-z-meters"] = "optical-z-meters"
    calibration_version: Literal["mujoco-optical-z-up-v1"] = "mujoco-optical-z-up-v1"
    calibration_sha256: str
    rgbd_sha256: str
    intrinsics: tuple[tuple[float, ...], ...]
    camera_to_world: tuple[tuple[float, ...], ...]
    rgbd_uri: str | None = None


class SurfaceSubregion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bbox_xyxy: PixelBox
    status: Literal["measured", "insufficient", "degenerate", "mixed_or_nonplanar"]
    sampled_count: int = Field(ge=0, le=128)


class SurfaceSelectionFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    version: Literal["surface-selection-v1"] = "surface-selection-v1"
    valid_pixel_fraction: float = Field(ge=0, le=1)
    depth_range_m: tuple[float, float] | None = None
    max_neighbor_depth_jump_m: float | None = None
    neighbor_pairs: int = Field(ge=0)
    depth_jump_pairs: int = Field(ge=0)
    depth_jump_threshold_m: float = 0.01
    next_step: Literal[
        "review_measured_patch",
        "review_subregions",
        "select_larger_patch",
        "reobserve_or_reselect",
    ] = "reobserve_or_reselect"
    subregion_method: Literal["four-axis-halves-v1"] = "four-axis-halves-v1"
    subregions: tuple[SurfaceSubregion, ...] = Field(default=(), max_length=4)


class SurfaceRegionSamples(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bbox_xyxy: PixelBox
    selector: Literal["caller"] = "caller"
    pixel_count: int
    valid_pixel_count: int
    sampled_count: int
    feedback: SurfaceSelectionFeedback | None = None
    preprocessing_version: Literal["unfiltered-metric-roi-v1"] = (
        "unfiltered-metric-roi-v1"
    )


class SurfaceInspectionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measurement: SurfaceMeasurement
    source: SurfaceFrameEvidence
    region: SurfaceRegionSamples
    reference_region: SurfaceRegionSamples | None = None


class MotionPreviewParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    poses_xyzyaw: list[
        tuple[
            Coordinate,
            Coordinate,
            Coordinate,
            Annotated[float, Field(ge=-math.pi, le=math.pi, allow_inf_nan=False)],
        ]
    ] = Field(min_length=2, max_length=6)
    max_steps: int = Field(default=200, ge=1, le=400, strict=True)
    timeout_seconds: float = Field(default=30, gt=0, le=60, allow_inf_nan=False)


class SortVerifyParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order: list[Literal["milk", "bread", "cereal", "can"]] | None = Field(
        default=None,
        min_length=4,
        max_length=4,
        json_schema_extra={"x-robo-verification-refinement": True},
    )


class SimulatorSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    headless: bool = False
    task: SimulatorTask = "Lift"
    observation_mode: Literal["privileged", "rgbd"] = "rgbd"
    geometry_library: Literal["off", "h1-v8-v9"] = "h1-v8-v9"
    surface_inspection: bool = True
    posture_control: Literal["legacy", "joint_aware"] = "legacy"
    presentation: Literal["classic", "industrial"] = "classic"
    seed: int | None = None
    max_control_cycles: int | None = Field(default=None, ge=1, le=16000)
    evidence_dir: Path | None = None
    recording_dir: Path | None = None
    preview_path: Path | None = None

    @classmethod
    def from_environment(cls) -> SimulatorSettings:
        return cls.model_validate({
            "task": os.environ.get("ROBO_SIM_TASK", "Lift"),
            "observation_mode": os.environ.get("ROBO_SIM_OBSERVATION_MODE", "rgbd"),
            "geometry_library": os.environ.get("ROBO_SIM_GEOMETRY_LIBRARY", "h1-v8-v9"),
            "surface_inspection": os.environ.get("ROBO_SIM_SURFACE_INSPECTION", True),
            "posture_control": os.environ.get("ROBO_SIM_POSTURE_CONTROL", "legacy"),
            "presentation": os.environ.get("ROBO_SIM_PRESENTATION", "classic"),
            "seed": os.environ.get("ROBO_SIM_SEED") or None,
            "max_control_cycles": os.environ.get("ROBO_SIM_MAX_CONTROL_CYCLES") or None,
            "headless": os.environ.get("ROBO_SIM_HEADLESS", False),
            "evidence_dir": os.environ.get("ROBO_EVIDENCE_DIR") or None,
            "recording_dir": os.environ.get("ROBO_RECORDING_DIR") or None,
            "preview_path": os.environ.get("ROBO_SIM_PREVIEW_PATH") or None,
        })


__all__ = [
    "SimulatorSettings",
    "SimulatorTask",
    "TargetMoveParameters",
    "TargetMoveReport",
]
