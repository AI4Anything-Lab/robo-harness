"""Camera geometry and bounded plans for the live Stack simulator."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import dist, isfinite, pi
import re
from typing import Annotated, Any, Literal
import unicodedata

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
_BLOCK_OVERLAP_XY = 0.055
_BLOCK_STACK_DELTA = 0.025
_PICK_ABOVE = 0.09
_PLACEMENT_OFFSET = 0.029
_HOVER_OFFSET = 0.10
_GRASP_OFFSET = 0.018


type Item = Literal["can", "milk", "bread", "cereal"]
DEFAULT_ORDER: tuple[Item, ...] = ("can", "milk", "bread", "cereal")


def _validate_order(items: list[Item]) -> list[Item]:
    if len(items) != len(DEFAULT_ORDER) or set(items) != set(DEFAULT_ORDER):
        raise ValueError("Use each item exactly once")
    return items


type Order = Annotated[list[Item], AfterValidator(_validate_order)]


class FollowGoal(BaseModel):
    """A concrete, operator-previewed goal, compiled only after its predecessor passes."""

    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["place_on", "pick"]
    object: Color
    support: Color | None = None

    def validate_relation(self) -> None:
        if self.action == "place_on" and (
            not self.support or self.support == self.object
        ):
            raise ValueError("A placement needs a different supporting block.")
        if self.action == "pick" and self.support:
            raise ValueError("A pick has no support.")


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    action: Literal[
        "preview",
        "cancel_preview",
        "select",
        "table",
        "stack",
        "pick",
        "place_on",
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
    correction: bool = False
    manual_confirmation: bool = False
    after: list[FollowGoal] = Field(default_factory=list)
    order: Order | None = None
    plan_id: int | None = Field(default=None, ge=0)
    phase_id: int | None = Field(default=None, ge=0)
    proposal_id: int | None = Field(default=None, ge=0)
    review_id: str | None = Field(default=None, min_length=1, max_length=80)
    target: Color | None = None
    goal: (
        Literal["stack", "hover", "pick", "place_on", "place", "swap", "resume"] | None
    ) = None
    object: Color | None = None
    support: Color | None = None
    x: float | None = Field(default=None, ge=0, le=1)
    y: float | None = Field(default=None, ge=0, le=1)
    frame: int | None = Field(default=None, ge=0)
    text: str = Field(default="", max_length=400)
    source: Literal[
        "voice", "text", "pointer", "button", "realtime", "model", "playback", "system"
    ] = "button"


def _command_clause(text: str) -> tuple[str, bool]:
    """Canonicalize a complete local utterance without dropping arbitrary words."""
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    text = " ".join(re.sub(r"[。！、.!,]", " ", text).split())
    text = re.sub(
        r"(?:第\s*)?([一二两12])\s*(?:号|个)(?:积木|方块|块)?",
        lambda match: "红" if match[1] in {"1", "一"} else "绿",
        text,
    )
    text = re.sub(
        r"(?:block|cube|number|target|#)\s*(1|one|2|two)\b",
        lambda match: "red" if match[1] in {"1", "one"} else "green",
        text,
    )
    text = re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])", "", text)
    text = re.sub(r"([红绿])(?:色)?(?:方块|积木|块)?", r"\1", text)
    text = re.sub(r"\b(?:the )?(red|green)(?: (?:block|cube))?\b", r"\1", text)
    preview = bool(
        re.search(
            r"预览|预演|只看|看看|标一下|指给|标记|换|\b(?:preview|show|mark|switch)\b",
            text,
        )
    )
    if preview:
        limit = (
            r"(?:先|暂时)?(?:别|不要|不用|暂不|不许|不)(?:实际|真的|直接|立即|马上)?(?:执行|运行|移动|动|操作)"
            r"|\b(?:do not|don't|without|no) (?:run|running|execute|executing|execution|move|moving|movement|motion)(?: it)?\b"
        )
        text = re.sub(rf"^(?:{limit})|(?:{limit})$", "", text, count=1).strip()
    text = re.sub(r"^(?:请先|请|帮我|麻烦|现在|please )*", "", text)
    text = re.sub(
        r"^(?:(?:先|只)?(?:预览|预演)(?:一下)?|只看看?|(?:only )?preview (?:the )?)",
        "",
        text,
    )
    return re.sub(r"(?:一下|吧)$", "", text).strip(), preview


def authorized_local_command(cmd: Control) -> bool:
    """Recheck the original words and the exact proposed action at the control boundary."""
    clause, preview_only = _command_clause(cmd.text)
    preview = cmd.action == "preview"
    if (
        (preview_only and not preview)
        or cmd.after
        or cmd.x is not None
        or cmd.y is not None
    ):
        return False
    if not preview and cmd.goal is not None:
        return False
    goal = cmd.goal if preview else cmd.action
    if goal == "resume":
        return bool(
            re.fullmatch(r"继续|执行|开始|恢复|运行|go|run|resume|continue", clause)
        )
    if goal == "stack":
        return bool(
            re.fullmatch(
                r"堆叠|叠起来|stack(?: red)?|(?:把|将)?红(?:堆叠|叠)(?:到|在|至)?绿上面?|stack red (?:on|onto|on top of) green",
                clause,
            )
        )
    if goal == "place":
        return (
            (
                cmd.object == "red"
                if "红" in clause or "red" in clause
                else not cmd.object
            )
            and not cmd.target
            and bool(
                re.fullmatch(
                    r"(?:把|将)?红?放(?:到|在)?[这那]里?|(?:put|place) (?:it |red )?here",
                    clause,
                )
            )
        )
    return _target_matches(cmd, goal, clause, preview_only)


def _target_matches(
    cmd: Control, goal: str | None, clause: str, preview_only: bool
) -> bool:
    color = cmd.target if goal == "hover" else cmd.object
    if (
        not color
        or (goal == "hover" and cmd.object)
        or (goal != "hover" and cmd.target)
    ):
        return False
    zh = "红" if color == "red" else "绿"
    if goal == "hover":
        return bool(
            re.fullmatch(
                rf"(?:悬停在?|移到){zh}(?:上方|上面|上)?(?:悬停)?|hover (?:(?:over|above) )?{color}",
                clause,
            )
            or (
                preview_only
                and re.fullmatch(
                    rf"(?:换成|标一下|看看|标记)?{zh}|(?:(?:show|mark|switch to) )?{color}",
                    clause,
                )
            )
        )
    if goal == "pick":
        verb = r"(?:拿起|拿住|抓起|拾起|夹起|抓住)"
        return bool(
            re.fullmatch(
                rf"(?:{verb}{zh}|(?:把|将){zh}{verb}来?)(?:(?:并|然后)?保持(?:夹持|不动|住)?)?"
                rf"|(?:pick up|grasp|lift|take) {color}(?: and hold(?: it)?)?|pick {color} up",
                clause,
            )
            or (
                preview_only
                and re.fullmatch(rf"(?:picking up|grasping|lifting) {color}", clause)
            )
        )
    if goal == "place_on" and cmd.support and color != cmd.support:
        other = "绿" if color == "red" else "红"
        return bool(
            re.fullmatch(
                rf"(?:把|将)?{zh}(?:堆叠|叠|放|移|摆)(?:到|在|至)?{other}上面?"
                rf"|(?:stack|put|place|move) {color} (?:on|onto|on top of) {cmd.support}",
                clause,
            )
            or (
                preview_only
                and re.fullmatch(
                    rf"(?:(?:putting|placing) )?{color} (?:on|onto|on top of) {cmd.support}",
                    clause,
                )
            )
        )
    return False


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
    opening: float | None = None
    red_near_hand: Point | None = None
    green_near_hand: Point | None = None

    def object_point(self, color: Color) -> Point | None:
        return self.red if color == "red" else self.green

    def object_near_hand(self, color: Color) -> Point | None:
        return self.red_near_hand if color == "red" else self.green_near_hand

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

    def staging_point(self, *, next_pick: Point | None = None) -> Point:
        """Keep room for the next approach when the wrist has to realign."""
        visible = [p for p in (self.red, self.green) if p is not None]
        if not visible:
            raise ValueError("Need a visible block before choosing temporary space")
        candidates: list[tuple[float, float, float]] = []
        for x in (-0.16, -0.08, 0.0, 0.08, 0.16):
            for y in (-0.16, -0.08, 0.0, 0.08, 0.16):
                try:
                    point = self.clear_point(x, y)
                except ValueError:
                    continue
                # Turning to a top-down grasp directly from a far corner can
                # exhaust wrist travel before the next approach reaches its target.
                if next_pick and dist(point[:2], (0, 0)) > _WORKSPACE:
                    continue
                clearance = min(
                    dist(point[:2], object_point[:2]) for object_point in visible
                )
                candidates.append((clearance, x, y))
        if not candidates:
            raise ValueError("No clear, reachable table space for temporary placement")
        _, x, y = max(candidates)
        return self.clear_point(x, y)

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
    object_color: Color
    pick: Point
    destination: Point
    steps: list[Step]
    support_color: Color | None = None
    point: Point | None = None
    held: bool = False

    def path(self, view: View) -> list[Pixel | None]:
        return [
            view.project(view.hand),
            *[view.project(s.position) for s in self.steps if s.position],
        ]


@dataclass(frozen=True)
class StageIntent:
    goal: str
    object_color: Color
    support_color: Color | None = None
    point: Point | None = None


_TABLE_TOLERANCE = 0.025
_MIN_TOP = 0.83
_MAX_TOP = 0.865
_MIN_OPENING = 0.035
_MAX_OPENING = 0.067
_GRIP_XY = 0.035
_GRIP_Z = 0.045


def grip_evidence(view: View, color: Color) -> bool:
    p = view.object_near_hand(color) or view.object_point(color)
    return bool(
        p
        and view.opening is not None
        and _MIN_OPENING < view.opening < _MAX_OPENING
        and dist(view.hand[:2], p[:2]) < _GRIP_XY
        and abs(view.hand[2] - p[2]) < _GRIP_Z
    )


_OPEN_FINGERS = 0.07
_TOLERANCE_XY = 0.015


def can_reobserve(view: View, color: Color, last_pick: Point) -> bool:
    """An open, empty hand can back out along its recent vertical approach."""
    near = view.object_near_hand(color)
    return bool(
        view.opening is not None
        and view.opening >= _OPEN_FINGERS
        and view.object_point(color) is None
        and near
        and dist(near[:2], last_pick[:2]) < _GRIP_XY
        and dist(view.hand[:2], last_pick[:2]) < _TOLERANCE_XY
        and abs(view.hand[2] - last_pick[2]) < _PICK_ABOVE
    )


def observation_retreat(view: View, color: Color, last_pick: Point) -> Plan:
    if not can_reobserve(view, color, last_pick):
        raise ValueError(
            "Cannot confirm an open, empty gripper over the occluded block."
        )
    x, y, z = view.hand
    above = (x, y, max(z, last_pick[2] + _HOVER_OFFSET))
    return Plan(
        "reobserve", color, last_pick, above, [move("withdraw", above, settle=6)]
    )


def recovery_lift(view: View, color: Color) -> Plan:
    if not grip_evidence(view, color):
        raise ValueError(
            "Grip uncertain. Check the fingers and reset the scene before moving."
        )
    x, y, z = view.hand
    above = (x, y, max(z, 0.96))
    return Plan("pick", color, view.hand, above, [move("lift", above, settle=6)])


def on_table(p: Point | None) -> bool:
    return p is not None and _MIN_TOP <= p[2] <= _MAX_TOP


def swap_targets(view: View) -> dict[Color, Point]:
    if (
        not view.red
        or not view.green
        or not on_table(view.red)
        or not on_table(view.green)
    ):
        raise ValueError(
            "Swap needs both blocks visible and resting separately on the table."
        )
    if dist(view.red[:2], view.green[:2]) < _MIN_CLEARANCE:
        raise ValueError("The original positions are too close to exchange safely.")
    return {"red": (*view.green[:2], _TABLE), "green": (*view.red[:2], _TABLE)}


def table_stages(
    view: View, targets: dict[Color, Point], held: Color | None
) -> list[StageIntent]:
    """Resolve occupied table destinations, breaking cycles via a spare position.

    Only the first move is executed. The rest are estimates for the preview.
    Recompile using measured positions after each verified release.
    """
    positions: dict[Color, Point] = {}
    for color in targets:
        p = view.object_point(color)
        if held == color:
            continue
        if not p or not on_table(p):
            raise ValueError(
                f"Cannot confirm {color} on the table. Check the camera before continuing."
            )
        positions[color] = p
    result = []
    while True:
        pending: list[Color] = [
            c
            for c, d in targets.items()
            if c not in positions or dist(positions[c][:2], d[:2]) >= _TABLE_TOLERANCE
        ]
        if not pending:
            return result
        available: list[Color] = [
            c
            for c in pending
            if all(
                dist(targets[c][:2], p[:2]) >= _MIN_CLEARANCE
                for other, p in positions.items()
                if other != c
            )
        ]
        if held:
            color = held
            held = None
            if color in available:
                dest = targets[color]
            else:
                dest = view.staging_point()
                if any(
                    dist(dest[:2], d[:2]) < _MIN_CLEARANCE for d in targets.values()
                ):
                    raise ValueError(
                        "No safe temporary destination for the held block."
                    )
        elif available:
            color = available[0]
            dest = targets[color]
        else:
            if result:
                raise ValueError("No clear path to the requested table arrangement.")
            color = pending[0]
            other: Color = "green" if color == "red" else "red"
            # The current grasp uses the free wrist orientation outside the
            # central strip. Reserve a shorter return route for fixed-yaw picks.
            realign = (
                abs(positions[color][0]) >= _NEAR_X
                and abs(positions[other][0]) < _NEAR_X
            )
            dest = view.staging_point(next_pick=positions[other] if realign else None)
            if any(dist(dest[:2], d[:2]) < _MIN_CLEARANCE for d in targets.values()):
                raise ValueError("Temporary placement would block a destination.")
        if max(abs(dest[0]), abs(dest[1])) > _WORKSPACE:
            raise ValueError("A table destination is outside the reachable work area.")
        result.append(StageIntent("place", color, point=dest))
        positions[color] = dest


def alternate_approach(view: View, job: Plan, prior_pick: Point) -> Plan:
    """Turn a square block's grasp by a quarter-turn after a fixed-yaw stall."""
    if (
        job.goal != "place"
        or job.held
        or view.opening is None
        or view.opening < _OPEN_FINGERS
    ):
        raise ValueError("Confirm an open, empty gripper before changing the approach.")
    if (
        not on_table(view.red)
        or not on_table(view.green)
        or dist(job.pick, prior_pick) >= _TABLE_TOLERANCE
        or view.hand[2] < job.pick[2] + _GRIP_Z
    ):
        raise ValueError(
            "Cannot verify clearance and both blocks after the stall. Inspect the scene and reset."
        )
    steps = [
        replace(step, parameters={**step.parameters, "target_yaw_rad": pi / 2})
        if step.action == "move_to" and step.parameters.get("target_yaw_rad") == 0.0
        else step
        for step in job.steps
    ]
    if steps == job.steps:
        raise ValueError(
            "No alternate wrist approach available. Inspect the scene and reset."
        )
    return replace(job, steps=steps)


def _obstruction(view: View, lower: Color, upper: Color) -> bool:
    low = view.object_point(lower)
    high = view.object_point(upper)
    if low is None or high is None:
        raise ValueError("Need a clear RGB-D measurement of both blocks")
    return (
        max(abs(low[0] - high[0]), abs(low[1] - high[1])) < _BLOCK_OVERLAP_XY
        and high[2] - low[2] > _BLOCK_STACK_DELTA
    )


def task_stages(
    view: View,
    goal: str,
    object_color: Color,
    point: Point | None = None,
    *,
    support_color: Color | None = None,
    held: Color | None = None,
    verified_on: tuple[Color, Color] | None = None,
) -> list[StageIntent]:
    """Compile an observed object goal into safe stages with fresh-view seams."""
    if held and goal != "hover" and object_color != held:
        raise ValueError(f"The gripper is holding {held}, not {object_color}")
    if goal == "stack":
        return task_stages(
            view,
            "place_on",
            "red",
            point,
            support_color="green",
            held=held,
            verified_on=verified_on,
        )
    if goal == "pick":
        return _pick_stages(view, object_color, held, verified_on)
    if goal == "place_on":
        return _place_on_stages(view, object_color, support_color, held, verified_on)
    if goal in {"place", "hover"}:
        return _simple_stage(view, goal, object_color, point, held)
    raise ValueError(f"Unsupported object goal: {goal}")


def _pick_stages(
    view: View,
    color: Color,
    held: Color | None,
    verified_on: tuple[Color, Color] | None,
) -> list[StageIntent]:
    if held:
        raise ValueError("Release the held block before picking up another")
    other: Color = "green" if color == "red" else "red"
    if view.object_point(color) is None:
        # A previous RGB-D-verified relation can establish that the other,
        # visible block is covering this target. Move it aside, then reobserve.
        if verified_on == (other, color) and view.object_point(other) is not None:
            return [
                StageIntent(
                    "place",
                    other,
                    point=view.staging_point(
                        next_pick=view.object_point(color) or view.object_point(other)
                    ),
                ),
                StageIntent("pick", color),
            ]
        raise ValueError(f"Block {color} is not clearly visible")
    if view.object_point(other) is None:
        if verified_on != (color, other):
            raise ValueError(
                "Cannot locate the other block. Check the camera or reset."
            )
        return [StageIntent("pick", color)]
    if _obstruction(view, color, other):
        return [
            StageIntent(
                "place",
                other,
                point=view.staging_point(
                    next_pick=view.object_point(color) or view.object_point(other)
                ),
            ),
            StageIntent("pick", color),
        ]
    return [StageIntent("pick", color)]


def _place_on_stages(
    view: View,
    color: Color,
    support: Color | None,
    held: Color | None,
    verified_on: tuple[Color, Color] | None,
) -> list[StageIntent]:
    if support is None:
        raise ValueError("Choose which block should support the placement")
    if color == support:
        raise ValueError("A block cannot be placed on itself")
    support_point = view.object_point(support)
    upper = view.object_point(color)
    if (
        not held
        and verified_on == (color, support)
        and upper
        and (support_point is None or _obstruction(view, support, color))
    ):
        raise ValueError(
            "The verified stack already matches the request. No movement needed."
        )
    if support_point is None:
        raise ValueError(f"Block {support} is not clearly visible")
    if view.object_point(color) is None and held != color:
        if held is None and verified_on == (support, color):
            return [
                StageIntent(
                    "place",
                    support,
                    point=view.staging_point(
                        next_pick=view.object_point(color) or support_point
                    ),
                ),
                StageIntent("place_on", color, support),
            ]
        raise ValueError(f"Block {color} is not clearly visible")
    if not held and _obstruction(view, color, support):
        return [
            StageIntent(
                "place",
                support,
                point=view.staging_point(
                    next_pick=view.object_point(color) or support_point
                ),
            ),
            StageIntent("place_on", color, support),
        ]
    return [StageIntent("place_on", color, support)]


def _simple_stage(
    view: View, goal: str, color: Color, point: Point | None, held: Color | None
) -> list[StageIntent]:
    if goal == "place" and point is None:
        raise ValueError("Choose a clear point on the table first")
    if view.object_point(color) is None and held != color:
        raise ValueError(f"Block {color} is not clearly visible")
    return [StageIntent(goal, color, point=point)]


def plan(
    view: View,
    goal: str,
    color: Color,
    point: Point | None,
    *,
    support: Color | None = None,
    held: Color | None = None,
) -> Plan:
    if goal == "stack":
        support = support or "green"
        color = "red"
        goal = "place_on"
    if goal == "pick" and held:
        raise ValueError("Release the held block before picking up another")
    source = held or color
    source_point = view.object_point(source)
    if source_point is None and held:
        source_point = view.object_near_hand(source)
    if source_point is None and held:
        # The gripper may obscure the held cube. Its top face is offset from
        # the measured tool center by the Panda finger/object geometry.
        source_point = (view.hand[0], view.hand[1], view.hand[2] - 0.09)
    if source_point is None:
        raise ValueError(f"Block {source} is not clearly visible")
    if goal == "hover":
        return _hover_plan(view, color, source_point)
    if goal == "pick":
        return _pick_plan(view, color, source_point)
    if goal == "place_on":
        if support is None:
            raise ValueError("Choose which block should support the placement")
        support_point = view.object_point(support)
        if support_point is None:
            raise ValueError(f"Block {support} is not clearly visible")
        dest = support_point
    elif goal == "place":
        if point is None:
            raise ValueError("Choose a clear point on the table first")
        dest = point
        support = None
    else:
        raise ValueError(f"Unsupported object goal: {goal}")
    return _place_plan(view, goal, color, source_point, dest, support, point, held)


def _hover_plan(view: View, color: Color, source: Point) -> Plan:
    target = view.object_point(color)
    if target is None:
        raise ValueError(f"Block {color} is not clearly visible")
    return Plan(
        goal="hover",
        object_color=color,
        pick=source,
        destination=target,
        steps=[
            move("hover", (target[0], target[1], target[2] + _HOVER_OFFSET), settle=6)
        ],
    )


def _grasp_steps(
    view: View, color: Color, source: Point, *, open_first: bool
) -> tuple[list[Step], float | None, Point]:
    other: Color = "green" if color == "red" else "red"
    other_point = view.object_point(other)
    high = max(source[2], other_point[2] if other_point else source[2]) + _PICK_ABOVE
    yaw = 0.0 if abs(source[0]) < _NEAR_X else None
    above = (source[0], source[1], high)
    steps = [Step("open", "gripper_open", {})] if open_first else []
    steps.extend([
        move("approach", above, yaw),
        move(
            "descend",
            (source[0], source[1], source[2] - _GRASP_OFFSET),
            yaw,
            tight=True,
        ),
        Step("grasp", "gripper_close", {}),
        move("lift", above, yaw),
    ])
    return steps, yaw, above


def _pick_plan(view: View, color: Color, source: Point) -> Plan:
    steps, _, _ = _grasp_steps(view, color, source, open_first=True)
    return Plan(
        goal="pick",
        object_color=color,
        pick=source,
        destination=(source[0], source[1], source[2] + _HOVER_OFFSET),
        steps=steps,
    )


def _place_plan(
    view: View,
    goal: str,
    color: Color,
    source: Point,
    destination: Point,
    support: Color | None,
    point: Point | None,
    held: Color | None,
) -> Plan:
    grasp, yaw, above = _grasp_steps(view, color, source, open_first=held is None)
    if held:
        # The tool is already at its measured lift height. Re-adding the lift
        # offset to a partially visible held face gives a spurious high arc.
        above = (
            view.hand[0],
            view.hand[1],
            max(view.hand[2], destination[2] + _PICK_ABOVE),
        )
        grasp = [move("lift", above, yaw)] if above[2] > view.hand[2] else []
    over = (destination[0], destination[1], above[2])
    final = (destination[0], destination[1], destination[2] + _PLACEMENT_OFFSET)
    dx, dy = abs(source[0] - destination[0]), abs(source[1] - destination[1])
    yaw = 0.0 if dx < _NEAR_X and dy < _NEAR_Y else yaw
    return Plan(
        goal=goal,
        object_color=held or color,
        pick=source,
        destination=destination,
        support_color=support,
        point=point,
        held=held is not None,
        steps=[
            *grasp,
            move("transfer", over, yaw, tight=True),
            move("lower", final, yaw, tight=True),
            Step("release", "gripper_open", {}),
            move("retreat", over, yaw, settle=8),
        ],
    )


def _hover_error(job: Plan, view: View) -> str | None:
    target = view.object_point(job.object_color)
    if target and dist(target, job.destination) > _DRIFT:
        return "Hover target moved. Select it again."
    if not target and dist(view.hand, job.destination) > _OCCLUSION:
        return "Lost sight of hover target."
    return None


def _support_error(job: Plan, phase: str, view: View) -> str | None:
    if not job.support_color:
        return None
    if phase in {"release", "retreat"}:
        return None
    support = view.object_point(job.support_color)
    if not support and dist(view.hand, job.destination) > _OCCLUSION:
        return f"Lost sight of block {job.support_color}. Check the camera."
    if support and dist(job.destination, support) > _DRIFT:
        return f"Support block {job.support_color} moved. Check the destination."
    return None


def tracking_error(job: Plan, phase: str, view: View) -> str | None:
    object_point = view.object_point(job.object_color)
    if (
        phase in {"open", "approach", "descend"}
        and object_point
        and dist(job.pick, object_point) > _DRIFT
    ):
        return f"Block {job.object_color} moved. Check the new location."
    if phase == "withdraw":
        return _withdraw_error(job, object_point, view)
    if phase == "hover":
        return _hover_error(job, view)
    if not object_point and phase in {"open", "approach", "descend"}:
        if dist(view.hand, job.pick) > _OCCLUSION:
            return f"Lost sight of block {job.object_color}. Check the camera."
    if phase in {"lift", "transfer", "lower"}:
        reason = _held_error(job, object_point, view)
        if reason:
            return reason
    return _support_error(job, phase, view)


def _held_error(job: Plan, object_point: Point | None, view: View) -> str | None:
    observed_object = object_point or view.object_near_hand(job.object_color)
    if view.opening is None:
        return "Lost gripper feedback. Check the camera and reset."
    if view.opening < _MIN_OPENING or view.opening > _MAX_OPENING:
        return "Grip lost. Check the block and reset the scene."
    if observed_object and dist(view.hand, observed_object) > _DROP:
        return "The block is no longer near the gripper."
    return None


def _withdraw_error(job: Plan, object_point: Point | None, view: View) -> str | None:
    if view.opening is None or view.opening < _OPEN_FINGERS:
        return "Cannot confirm open fingers during withdrawal."
    if dist(view.hand[:2], job.destination[:2]) > _TOLERANCE_XY:
        return "Gripper drifted off the vertical observation path."
    if object_point and dist(object_point, job.pick) > _DRIFT:
        return "The occluded block moved. Inspect the scene before continuing."
    return None
