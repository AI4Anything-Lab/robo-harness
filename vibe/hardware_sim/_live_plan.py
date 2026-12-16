"""Camera geometry and bounded plans for the live Stack simulator."""

from __future__ import annotations

from dataclasses import dataclass
from math import dist, isfinite
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue

type Point = tuple[float, float, float]
type Pixel = tuple[float, float]
type Color = Literal["red", "green"]

_MIN_FACE = 8
_BAND = 0.003
_HALF_SPAN = 0.04
_MIN_WIDTH = 0.02
_MIN_CLEARANCE = 0.07
_TABLE = 0.80
_WORKSPACE = 0.18
_DRIFT = 0.025
_DROP = 0.075
_OCCLUSION = 0.14
_NEAR_X = 0.06
_NEAR_Y = 0.10


type Item = Literal["can", "milk", "bread", "cereal"]
DEFAULT_ORDER: tuple[Item, ...] = ("can", "milk", "bread", "cereal")


def _validate_order(items: list[Item]) -> list[Item]:
    if len(items) != len(DEFAULT_ORDER) or set(items) != set(DEFAULT_ORDER):
        raise ValueError("Use each item exactly once")
    return items


type Order = Annotated[list[Item], AfterValidator(_validate_order)]


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    action: Literal[
        "preview",
        "select",
        "table",
        "stack",
        "place",
        "hover",
        "resume",
        "stop",
        "reset",
        "verify",
        "note",
        "propose",
        "approve",
        "discard",
        "review",
        "cancel_review",
    ]
    revision: int = Field(ge=0)
    order: Order | None = None
    plan_id: int | None = Field(default=None, ge=0)
    phase_id: int | None = Field(default=None, ge=0)
    proposal_id: int | None = Field(default=None, ge=0)
    review_id: str | None = Field(default=None, min_length=1, max_length=80)
    target: Color | None = None
    goal: Literal["stack", "hover", "place"] | None = None
    x: float | None = Field(default=None, ge=0, le=1)
    y: float | None = Field(default=None, ge=0, le=1)
    frame: int | None = Field(default=None, ge=0)
    text: str = Field(default="", max_length=400)
    source: Literal[
        "voice", "text", "pointer", "button", "realtime", "model", "playback", "system"
    ] = "button"


def top_face(cloud: dict[str, Any]) -> Point | None:
    """Estimate the top face from measured points as in the Stack trim policy."""
    if not cloud.get("ok"):
        return None
    points = [p for p in cloud["points"] if all(map(isfinite, p))]
    for _ in range(3):
        if len(points) < _MIN_FACE:
            break
        top = max(p[2] for p in points)
        face = [p for p in points if p[2] >= top - _BAND]
        if len(face) < _MIN_FACE:
            points = [p for p in points if p[2] < top - _BAND]
            continue
        center = [sum(p[i] for p in face) / len(face) for i in range(2)]
        kept = [
            p
            for p in face
            if all(abs(p[i] - center[i]) <= _HALF_SPAN for i in range(2))
        ]
        if 10 * len(kept) < 9 * len(face) or len(kept) < _MIN_FACE:
            return None
        left, front, _ = map(min, zip(*kept, strict=True))
        right, back, z = map(max, zip(*kept, strict=True))
        if min(right - left, back - front) > _MIN_WIDTH:
            return ((left + right) / 2, (front + back) / 2, z)
        break
    return None


@dataclass(frozen=True)
class View:
    red: Point | None
    green: Point | None
    hand: Point
    intrinsics: Any
    pose: Any
    size: int

    def project(self, p: Point | None) -> Pixel | None:
        if p is None:
            return None
        projection = self.intrinsics @ self.pose[:3, :3].T @ (p - self.pose[:3, 3])
        return (
            float(projection[0] / projection[2] / self.size),
            float(projection[1] / projection[2] / self.size),
        )

    def on_table(self, x: float, y: float) -> Point:
        import numpy as np

        ray = self.pose[:3, :3] @ np.linalg.solve(
            self.intrinsics, [x * self.size, y * self.size, 1]
        )
        origin = self.pose[:3, 3]
        if ray[2] >= 0:
            raise ValueError("Pick a visible spot on the table")
        p = origin + ray * ((_TABLE - origin[2]) / ray[2])
        return self.clear_point(float(p[0]), float(p[1]))

    def clear_point(self, x: float, y: float) -> Point:
        p = (x, y, _TABLE)
        if max(abs(x), abs(y)) > _WORKSPACE:
            raise ValueError("Choose a point inside the dashed work area")
        if any(
            c and dist(c[:2], p[:2]) < _MIN_CLEARANCE for c in (self.red, self.green)
        ):
            raise ValueError("Choose a clear spot away from both blocks")
        return p

    def from_grid(self, x: float, y: float) -> Point:
        return self.clear_point((2 * x - 1) * _WORKSPACE, (2 * y - 1) * _WORKSPACE)

    def targets(self) -> dict[str, Any]:
        return {
            "red": self.red,
            "green": self.green,
            "span": _WORKSPACE,
            "height": _TABLE,
        }

    def overlay(self) -> dict[str, Any]:
        return {
            "red": self.project(self.red),
            "green": self.project(self.green),
            "hand": self.project(self.hand),
            "table": [
                self.project((i * _WORKSPACE, j * _WORKSPACE, _TABLE))
                for i, j in [(-1, -1), (-1, 1), (1, 1), (1, -1)]
            ],
        }


@dataclass(frozen=True)
class Step:
    phase: str
    action: str
    parameters: dict[str, JsonValue]
    position: Point | None = None


def move(
    phase: str,
    p: Point,
    yaw: float | None = None,
    *,
    tight: bool = False,
    settle: int = 3,
) -> Step:
    params: dict[str, JsonValue] = {
        "target_xyz": [*p],
        "target_yaw_rad": yaw,
        "settle_steps": settle,
    }
    if tight:
        params["tolerance_xyz"] = [0.005, 0.005, 0.006]
    return Step(phase, "move_to", params, p)


@dataclass(frozen=True)
class Plan:
    goal: str
    pick: Point
    destination: Point
    steps: list[Step]

    def path(self, view: View) -> list[Pixel | None]:
        return [
            view.project(view.hand),
            *[view.project(s.position) for s in self.steps if s.position],
        ]


def plan(view: View, goal: str, color: Color, point: Point | None) -> Plan:
    red, green = view.red, view.green
    if red is None or green is None:
        raise ValueError(
            "Need a clear view of both blocks. Reset the scene if occluded."
        )
    if goal == "hover":
        target = green if color == "green" else red
        return Plan(
            goal,
            red,
            target,
            [move("hover", (target[0], target[1], target[2] + 0.10), settle=6)],
        )
    if goal == "place" and point is None:
        raise ValueError("Click a clear spot on the table first")
    dest = point if goal == "place" and point else green
    high = max(green[2], red[2]) + 0.09
    dx, dy = abs(red[0] - green[0]), abs(red[1] - green[1])
    yaw = 0.0 if dx < dy and dx < _NEAR_X and dy < _NEAR_Y else None
    above = (red[0], red[1], high)
    over = (dest[0], dest[1], high)
    return Plan(
        goal,
        red,
        dest,
        [
            Step("open", "gripper_open", {}),
            move("approach", above, yaw),
            move("descend", (red[0], red[1], red[2] - 0.018), yaw, tight=True),
            Step("grasp", "gripper_close", {}),
            move("lift", above, yaw),
            move("transfer", over, yaw, tight=True),
            move("lower", (dest[0], dest[1], dest[2] + 0.029), yaw, tight=True),
            Step("release", "gripper_open", {}),
            move("retreat", over, yaw, settle=8),
        ],
    )


def _hover_error(job: Plan, view: View) -> str | None:
    target = view.green if job.pick != job.destination else view.red
    if target and dist(target, job.destination) > _DRIFT:
        return "Hover target moved. Select it again."
    if not target and dist(view.hand, job.destination) > _OCCLUSION:
        return "Lost sight of hover target."
    return None


def _support_error(job: Plan, view: View) -> str | None:
    if not view.green and dist(view.hand, job.destination) > _OCCLUSION:
        return "Lost sight of green. Check the camera."
    if view.green and dist(job.destination, view.green) > _DRIFT:
        return "Green block moved. Check the destination."
    return None


def tracking_error(job: Plan, phase: str, view: View) -> str | None:
    if (
        phase in {"open", "approach", "descend"}
        and view.red
        and dist(job.pick, view.red) > _DRIFT
    ):
        return "Red block moved. Check the new location."
    if phase == "hover":
        return _hover_error(job, view)
    if (
        phase in {"open", "approach", "descend"}
        and not view.red
        and dist(view.hand, job.pick) > _OCCLUSION
    ):
        return "Lost sight of red. Check the camera."
    if (
        phase in {"lift", "transfer", "lower"}
        and view.red
        and dist(view.hand, view.red) > _DROP
    ):
        return "The block is no longer near the gripper."
    if job.goal == "stack" and phase not in {"release", "retreat"}:
        return _support_error(job, view)
    return None
