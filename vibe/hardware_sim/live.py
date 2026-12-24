"""Single-owner, interruptible Stack experiment. Only the local simulator is reachable."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable
import contextlib
from math import dist, isfinite
import os
from pathlib import Path
import time
from typing import Any, Literal

from vibe.core.hardware import CommandStatus, HardwareCommand, HardwareRuntime
from vibe.hardware_sim import MUJOCO_PANDA_DEVICE_ID as PANDA, RobosuiteSimulatorAdapter
from vibe.hardware_sim._live_plan import (
    Color,
    Control,
    FollowGoal,
    Item,
    Plan,
    Point,
    StageIntent,
    Step,
    View,
    alternate_approach,
    authorized_local_command,
    can_reobserve,
    grip_evidence,
    observation_retreat,
    on_table,
    plan,
    recovery_lift,
    swap_targets,
    table_stages,
    task_stages,
    top_face,
    tracking_error,
)
from vibe.hardware_sim._sort_plan import Pick

_RUN = "live"
_PICK_RADIUS = 0.046
_PLACE_ERROR = 0.025
_FPS = 20
_CONSECUTIVE_ALERTS = 2
_FINGER_COUNT = 2
_TOLERANCE = 0.015
_HELD_DISTANCE = 0.075
_PICK_VERIFIED_HEIGHT = 0.025
_STACK_HEIGHT_MIN = 0.025
_STACK_HEIGHT_MAX = 0.09
_TABLE_TOP = 0.84


class _StalledMotion(ValueError):
    """The simulator disarmed after a loss of measured progress."""


def _prepare_panda_controller() -> None:
    """Compile Robosuite's Panda kernels before the first interruptible frame.

    These are pure numerical inputs. Never step an environment, reset an RNG or
    use the arm's control budget to warm a cache. Numba specializes on layout as
    well as dtype, including the rotation slice and column-major inertia matrix.
    """
    import numpy as np
    from robosuite.utils.control_utils import (
        nullspace_torques,
        opspace_matrices,
        orientation_error,
    )
    from robosuite.utils.transform_utils import mat2quat, quat2mat

    rotation = np.eye(3)
    mat2quat(np.eye(4)[:3, :3])
    quat2mat(np.array([0.0, 0.0, 0.0, 1.0]))
    orientation_error(rotation, rotation)
    inertia = np.eye(7, order="F")
    jacobian = np.eye(6, 7)
    nullspace = opspace_matrices(inertia, jacobian, jacobian[:3], jacobian[3:])[-1]
    rest = np.zeros(7)
    nullspace_torques(inertia, nullspace, rest, rest, rest)


class LiveCamera(RobosuiteSimulatorAdapter):
    """Deliver RGB-D observations between control cycles on the simulator thread."""

    _interactive_motion = True

    def __init__(
        self,
        seed: int,
        tick: Callable[[], Awaitable[None]],
        scene: Literal["Stack", "PickPlaceAll"] = "Stack",
    ) -> None:
        super().__init__(
            task=scene, seed=seed, show_viewer=False, observation_mode="rgbd"
        )
        self.tick = tick
        self._planning_samples: int | None = None

    def _software_sampling(self, *, moving: bool) -> None:
        """Use single-sample rasterization only in motion, keeping calibrated planning frames."""
        if self._task != "Stack" or os.environ.get("MUJOCO_GL") != "osmesa":
            return
        env = self._require_environment()
        context = env.sim._render_context_offscreen
        quality = env.sim.model.vis.quality
        if self._planning_samples is None:
            self._planning_samples = int(quality.offsamples)
        samples = 0 if moving else self._planning_samples
        if quality.offsamples != samples:
            quality.offsamples = samples
            context.con.free()
            context._set_mujoco_context_and_buffers()

    def locate(self, item: Item) -> Pick:
        from vibe.hardware_sim._sort_plan import locate

        self._camera_perception()
        if self._surface_frame is None:
            raise ValueError("No calibrated depth frame")
        return locate(item, *self._surface_frame)

    def display_simulation(self) -> Any:
        """Rigid body transforms for the viewer, separate from control observations."""
        return self._require_environment().sim

    frozen = False

    def _step_once(self, action: Any) -> None:
        # Stop may be awaiting trace I/O while a control loop is yielding.
        # A fresh scene has never received a control input. Advancing physics
        # here would cold-start the controller inside the stop timeout. The
        # adapter still disarms, stops recording and returns its own receipt.
        if self._cleanup_step and self._control_cycles_used == 0:
            return
        if self.frozen and not self._cleanup_step:
            raise asyncio.CancelledError
        self._software_sampling(moving=not self._cleanup_step)
        super()._step_once(action)

    async def _after_step(self) -> None:
        await self.tick()

    def capture(self) -> tuple[View, str]:
        import cv2

        cloud = self._camera_perception()
        rgb = self._camera_image()
        if rgb is None:
            raise ValueError("Missing camera image")
        if self._surface_frame is None:
            raise ValueError("Missing calibrated RGB-D frame")
        from vibe.hardware_sim._perception import color_point_near_hand

        depth, intrinsic, pose = self._surface_frame
        ok, data = cv2.imencode(
            ".jpg",
            rgb[:, :, ::-1],
            [cv2.IMWRITE_JPEG_QUALITY, 58 if self._task == "PickPlaceAll" else 82],
        )
        if not ok:
            raise ValueError("Camera encoder failed")
        import numpy as np

        hand = self._end_effector_position()
        fingers = self._float_values("robot0_gripper_qpos")
        opening = (
            abs(fingers[0] - fingers[1])
            if len(fingers) == _FINGER_COUNT and all(map(isfinite, fingers))
            else None
        )
        view = View(
            opening=opening,
            red=top_face(cloud),
            green=top_face(self._support_perception) if self._task == "Stack" else None,
            hand=hand,
            intrinsics=np.asarray(cloud["intrinsics"]),
            pose=np.asarray(cloud["camera_to_world"]),
            size=rgb.shape[0],
            red_near_hand=(
                color_point_near_hand(rgb, depth, intrinsic, pose, hand, "red")
                if self._task == "Stack"
                else None
            ),
            green_near_hand=(
                color_point_near_hand(rgb, depth, intrinsic, pose, hand, "green")
                if self._task == "Stack"
                else None
            ),
        )
        return view, base64.b64encode(data).decode("ascii")


class LiveStack:
    """One simulator instance, one control stream and a bounded frame history on disk."""

    scene: Literal["Stack", "PickPlaceAll"] = "Stack"
    default_goal = "none"

    def __init__(
        self,
        root: Path,
        seed: int,
        publish: Callable[[dict[str, Any]], None],
        *,
        pace: bool = True,
    ) -> None:
        self.root = root
        self.seed = seed
        self.publish = publish
        self.pace = pace
        self.start = time.monotonic()
        self.camera = LiveCamera(seed, self._tick, self.scene)
        self.runtime = HardwareRuntime(adapters=[self.camera], trace_dir=root)
        self.revision = 0
        self.frame = 0
        self.color: Color = "red"
        self.support: Color | None = None
        self.point: Point | None = None
        self.held_color: Color | None = None
        # Last placement relation verified from RGB-D. It lets the planner
        # recognize an intentionally reversed, now-occluded two-block stack.
        self.verified_on: tuple[Color, Color] | None = None
        self.destinations: dict[Color, Point] = {}
        self.interrupted_phase: str | None = None
        self.occluded_pick: tuple[Color, Point] | None = None
        self.stalled_pick: tuple[Color, Point] | None = None
        self.remaining_goals: list[FollowGoal] = []
        self.completed_goals: list[dict[str, Any]] = []
        self.recovery: Color | None = None
        self.missing_grip_since: int | None = None
        self.requested_goal: str | None = None
        self.requested_object: Color = "red"
        self.requested_support: Color | None = None
        self.requested_point: Point | None = None
        self.stage = 1
        self.stages = 1
        self.task: asyncio.Task[None] | None = None
        self.job: Plan | None = None
        self.inspection_job: Plan | None = None
        self.phase = "idle"
        self.status = "ready"
        self.goal = self.default_goal
        self.manual = False
        self.blocked = False
        self.contact = False
        self.fault = ""
        self.lease = ""
        self.image = ""
        self.view: View
        self.cycle = 0
        self.alerts = 0
        self.step_index = 0
        self.checks: dict[str, Any] = {}
        self.lock = asyncio.Lock()
        self.plan_id = 0
        self.phase_id = 0

    async def connect(self) -> None:
        await self.runtime.discover()
        await self.runtime.connect(PANDA, run_id=_RUN)
        await asyncio.to_thread(_prepare_panda_controller)
        self.capture()
        self.event("connected", "Panda · RGB-D")

    def event(self, kind: str, text: str = "", **extra: Any) -> None:
        self.publish({
            "kind": kind,
            "scene": self.scene,
            "plan_id": self.plan_id,
            "phase_id": self.phase_id,
            "step_id": self.step_index,
            "contact": self.contact,
            "held": self.held_color,
            "goal_index": len(self.completed_goals) + 1,
            "goal_count": len(self.completed_goals) + 1 + len(self.remaining_goals),
            "stage": self.stage,
            "stages": self.stages,
            "text": text,
            "revision": self.revision,
            "frame": self.frame,
            "phase": self.phase,
            "status": self.status,
            "cycle": self.cycle,
            "time": round(time.monotonic() - self.start, 3),
            **extra,
        })

    def capture(self) -> None:
        self.view, self.image = self.camera.capture()
        self.frame += 1
        self.show()

    def show(self) -> None:
        self.event(
            "frame",
            image=self.image,
            overlay=self.view.overlay(),
            targets=self.view.targets(),
            step=self.step_index,
            seed=self.seed,
            hand=self.view.hand,
            waypoints=[
                step.position
                for step in self.job.steps[self.step_index :]
                if step.position
            ]
            if self.job
            else [],
            selected=self.color,
            object=self.color,
            support=self.support,
            held=self.held_color,
            requested_goal=self.requested_goal,
            requested_object=self.requested_object if self.requested_goal else None,
            requested_support=self.requested_support,
            verified_on=self.verified_on,
            destinations=self.destinations,
            interrupted_phase=self.interrupted_phase,
            reobserve=self.occluded_pick[0] if self.occluded_pick else None,
            alternate_approach=bool(self.stalled_pick),
            remaining_goals=[item.model_dump() for item in self.remaining_goals],
            recovery=self.recovery,
            problem=self.fault,
            phases=[step.phase for step in self.job.steps] if self.job else [],
            stage=self.stage,
            stages=self.stages,
            point=self.view.project(self.point),
            path=self.job.path(self.view) if self.job else [],
            checks=self.checks,
            goal=self.goal,
            locked=self.blocked
            or (self.contact and self.held_color is None and not self.recovery),
            manual=self.manual,
            can_resume=self._can_resume(),
        )

    async def _tick(self) -> None:
        self.cycle += 1
        before = time.monotonic()
        if self.scene == "PickPlaceAll" and self.cycle % 3:
            # Keep proprioception and depth fresh at control rate. Only encode
            # every third camera cycle for the longer four-item recording.
            self.camera._camera_perception()
        else:
            self.capture()
        if self.job and self.job.goal != "sort":
            reason = tracking_error(self.job, self.phase, self.view)
            if self.phase in {"lift", "transfer", "lower"}:
                color = self.job.object_color
                if self.view.object_point(color) or self.view.object_near_hand(color):
                    self.missing_grip_since = None
                elif self.missing_grip_since is None:
                    self.missing_grip_since = self.cycle
                elif self.cycle - self.missing_grip_since >= _FPS:
                    reason = "Lost visual contact with the held object. Check the camera and reset."
            else:
                self.missing_grip_since = None
            self.alerts = self.alerts + 1 if reason else 0
            if reason and self.alerts >= _CONSECUTIVE_ALERTS:
                self.fault = reason
                raise ValueError(reason)
        interval = 1 / _FPS if self.pace else 0
        await asyncio.sleep(max(0, interval - (time.monotonic() - before)))

    async def _halt(self, reason: str) -> bool:
        self.revision += 1
        self.camera.frozen = True
        self.status = "stopping"
        self.event("stopping", reason)
        try:
            async with asyncio.timeout(3):
                ack = await self.runtime.stop(PANDA, reason=reason, run_id=_RUN)
                if not ack.acknowledged:
                    raise ValueError("Missing stop receipt")
                if self.lease:
                    await self.runtime.release_lease(
                        PANDA, lease_id=self.lease, run_id=_RUN
                    )
                    self.lease = ""
        except Exception:
            self.blocked = True
            self.status = "unconfirmed"
            self.event("unconfirmed", "Stop unconfirmed · close this session")
            return False
        self.status = "stopped"
        self.event("stopped", reason, acknowledged=True)
        return True

    def _refresh_after_stop(self) -> bool:
        try:
            self.view, self.image = self.camera.capture()
        except Exception as exc:
            self.blocked = True
            self.fault = f"Cannot reobserve after stop. Reconnect the camera and reopen the session. {exc}"
            self.checks = {}
            self.status = "failed"
            self.event("fault", self.fault)
            self.show()
            return False
        self.frame += 1
        return True

    async def _interrupt(self, reason: str, *, correction: bool = False) -> None:
        outcome = self.status if self.status in {"passed", "failed"} else None
        uncertain_scene = self.status == "running" and self.job is not None
        interrupted = self.job if uncertain_scene and self.scene == "Stack" else None
        phase = self.phase
        if interrupted:
            self.occluded_pick = None
            self.interrupted_phase = phase
            self.recovery = None
            self.checks = {}
        uncertain_release = self.contact and phase in {"release", "retreat"}
        old = self.task
        ok = await self._halt(reason)
        if old and not old.done():
            old.cancel()
        if old:
            with contextlib.suppress(asyncio.CancelledError):
                await old
        self.task = None
        self.job = None
        self.phase = "idle"
        if uncertain_scene:
            self.verified_on = None
        if uncertain_release:
            self.held_color = None
            self.contact = True
        if correction:
            self._revoke_goal()
        if ok and self._refresh_after_stop():
            self._record_interruption(interrupted, phase, correction)
            if outcome and not correction:
                self.status = outcome
            self.show()
            if correction:
                self.event("revoked", "Interrupted plan withdrawn")

    def _revoke_goal(self) -> None:
        """Invalidate every confirmation without discarding safety observations."""
        self.plan_id += 1
        self.phase_id = self.step_index = 0
        self.stage = self.stages = 1
        self.phase = "idle"
        self.job = None
        self.inspection_job = None
        self.requested_goal = self.requested_support = self.requested_point = None
        self.destinations = {}
        self.remaining_goals = []
        self.completed_goals = []
        self.interrupted_phase = self.stalled_pick = self.recovery = None
        self.color = self.held_color or "red"
        self.support = self.point = None
        self.goal = "none"
        self.manual = True
        self.checks = {}

    def _record_interruption(
        self, interrupted: Plan | None, phase: str, correction: bool
    ) -> None:
        if not interrupted:
            return
        color = interrupted.object_color
        if self.contact:
            self.held_color = None
            if (
                not correction
                and phase in {"grasp", "lift", "transfer", "lower"}
                and grip_evidence(self.view, color)
            ):
                self.recovery = color
            else:
                self.fault = f"Cannot confirm grip after {phase}. Check the fingers and reset the scene."
        elif (
            phase in {"descend", "withdraw"}
            and not self.held_color
            and can_reobserve(self.view, color, interrupted.pick)
        ):
            self.occluded_pick = (color, interrupted.pick)

    def _can_resume(self) -> bool:
        """A displayed example or previous result never authorizes a new motion."""
        if self.blocked or not self.requested_goal or not self.plan_id:
            return False
        if self.status == "preview":
            return self.job is not None
        return bool(
            self.status == "stopped"
            and self.interrupted_phase
            and not self.stalled_pick
        )

    def _current_revision(self, cmd: Control) -> bool:
        return cmd.revision == self.revision

    async def control(self, cmd: Control) -> None:
        async with self.lock:
            if cmd.action == "note":
                self.event("note", cmd.text, source=cmd.source)
                return
            # A cancellation may follow an already queued preview on the same
            # observation. It cannot authorize motion or cross a new observation.
            cancelling = (
                cmd.action == "cancel_preview"
                and self.scene == "Stack"
                and cmd.source in {"button", "text", "voice", "realtime"}
                and cmd.frame == self.frame
                and cmd.revision + 1 == self.revision
                and self.status == "preview"
            )
            if (
                cmd.action != "stop"
                and not cancelling
                and not self._current_revision(cmd)
            ):
                self.event("rejected", "Expired instruction")
                return
            if (
                self.scene == "Stack"
                and cmd.source in {"voice", "text", "realtime"}
                and cmd.action not in {"stop", "cancel_preview", "verify"}
                and not authorized_local_command(cmd)
            ):
                if self.status == "preview" or self._can_resume():
                    await self._withdraw_proposal()
                self.event("rejected", "Specify one affirmative action and its target.")
                return
            if cmd.source == "model" and (
                cmd.action not in {"preview", "select", "propose", "stop"}
                or (cmd.action != "stop" and cmd.frame is None)
            ):
                self.event(
                    "rejected", "Models can only propose a plan from a measured frame"
                )
                return
            if cmd.action == "resume" and (
                (cmd.plan_id is not None and cmd.plan_id != self.plan_id)
                or (self.scene == "Stack" and self.status == "running")
            ):
                self.event("rejected", "Plan expired. Request a new preview.")
                return
            if (
                self.manual
                and cmd.source != "button"
                and cmd.action
                in {"stack", "hover", "pick", "place_on", "place", "resume"}
            ):
                self.event("rejected", "Press Run to confirm the preview")
                return
            self.event(
                "input",
                cmd.text or cmd.action,
                source=cmd.source,
                action=cmd.action,
                request_frame=cmd.frame,
                order=cmd.order,
                proposal_id=cmd.proposal_id,
                x=cmd.x,
                y=cmd.y,
            )
            try:
                if cmd.action == "cancel_preview" and self.scene == "Stack":
                    await self._withdraw_proposal()
                else:
                    await self._apply(cmd)
            except ValueError as exc:
                if self.scene == "Stack" and self.status not in {
                    "running",
                    "stopping",
                    "unconfirmed",
                }:
                    self.checks = {}
                    self.status = "rejected"
                    self.fault = str(exc)
                    self.job = None
                self.event("rejected", str(exc))
                self.show()

    async def _withdraw_proposal(self) -> None:
        if self.blocked:
            self.event("rejected", "Stop unconfirmed. Close this session.")
            return
        if self.status == "running":
            await self._interrupt("Operator stop", correction=True)
            return
        if self.status not in {"preview", "ready", "cancelled"} and not (
            self.requested_goal and self.interrupted_phase
        ):
            self.event("rejected", "No pending preview to cancel.")
            self.show()
            return
        # Invalidate the proposal and its confirmations without touching the
        # measured pose, the held block, or a verified support relation.
        self.revision += 1
        self._revoke_goal()
        self.status = "cancelled"
        self.fault = ""
        self.event("cancelled", "Preview cancelled")
        self.show()

    async def _inspect(self, cmd: Control) -> None:
        """Emit an independent inspection receipt without replacing the task's proof."""
        if self.status == "running":
            raise ValueError("Wait for motion to end")
        previous, job, fault = self.checks, self.job, self.fault
        self.job = self.job or self.inspection_job
        goal = cmd.goal or (
            "stack"
            if self.requested_goal == "stack" and self.goal == "place_on"
            else self.goal
        )
        try:
            await self._verify(goal)
        finally:
            self.checks, self.job, self.fault = previous, job, fault
        self.show()

    async def _apply(self, cmd: Control) -> None:
        if cmd.action == "stop":
            await self._interrupt("Operator stop", correction=cmd.correction)
            return
        if self.blocked:
            raise ValueError(self.fault or "Stop unconfirmed. Close this session.")
        if cmd.action == "verify":
            await self._inspect(cmd)
            return
        if (
            cmd.action in {"approve", "propose", "discard", "review", "cancel_review"}
            or cmd.order is not None
        ):
            raise ValueError("Choose the sorting scene first")
        if cmd.source == "model" and (
            self.status == "running" or cmd.frame != self.frame
        ):
            raise ValueError("Expired preview")
        stale = (
            cmd.action in {"select", "table"} or cmd.frame is not None
        ) and cmd.frame != self.frame
        if self.status == "running":
            await self._interrupt("Target changed")
            if cmd.frame is not None:
                stale = True
        if self.blocked:
            return
        if stale:
            raise ValueError("Camera changed. Select the latest frame.")
        if cmd.action == "reset":
            await self._reset()
            return
        preview = cmd.action in {"preview", "select", "table"}
        if self.contact and self.held_color is None and not self.recovery:
            raise ValueError(
                self.fault or "Grip uncertain. Check the fingers and reset the scene."
            )
        if (
            self.stalled_pick
            and cmd.action == "resume"
            and (self.status != "preview" or cmd.source != "button")
        ):
            raise ValueError(
                "Request a fresh recovery preview and confirm it with Run."
            )
        if cmd.action == "resume" and not self._can_resume():
            if self.status == "stopped" and self.manual:
                raise ValueError("Select and confirm a fresh preview.")
            self.event("rejected", "No pending plan. Request a new preview.")
            if self.status != "cancelled":
                self.show()
            return
        self._start_goal(cmd, preview)

    def _compile_goal(
        self,
        goal: str,
        color: Color,
        support: Color | None,
        point: Point | None,
        *,
        continuing: bool,
    ) -> tuple[StageIntent, Plan, int, dict[Color, Point]]:
        destinations: dict[Color, Point] = {}
        if goal == "swap":
            if not continuing and (self.held_color or self.recovery):
                raise ValueError("Place the held block on the table before swapping.")
            destinations = self.destinations if continuing else swap_targets(self.view)
        if self.occluded_pick and self.view.object_point(self.occluded_pick[0]) is None:
            covered, last_pick = self.occluded_pick
            if (
                goal not in {"pick", "place_on"}
                or color != covered
                or self.contact
                or self.held_color
            ):
                raise ValueError(
                    "First reobserve the occluded target with the gripper open, or reset."
                )
            stage = StageIntent("reobserve", color)
            return stage, observation_retreat(self.view, color, last_pick), 2, {}
        if self.recovery:
            if not continuing or not self.requested_goal:
                raise ValueError(
                    "Confirm the interrupted lift first, or reset the scene."
                )
            stage = StageIntent("pick", self.recovery)
            job = recovery_lift(self.view, self.recovery)
            stages = 1 if goal == "pick" and self.recovery == color else 2
        else:
            if goal == "swap":
                intents = table_stages(self.view, destinations, self.held_color)
                if not intents:
                    raise ValueError("The table arrangement is already satisfied.")
            else:
                intents = task_stages(
                    self.view,
                    goal,
                    color,
                    point,
                    support_color=support,
                    held=self.held_color,
                    verified_on=self.verified_on,
                )
            stage = intents[0]
            job = self._stage_plan(stage)
            if continuing and self.stalled_pick:
                color_at_stop, prior_pick = self.stalled_pick
                if job.object_color != color_at_stop:
                    raise ValueError(
                        "The exchange changed after the stall. Inspect the scene and reset."
                    )
                job = alternate_approach(self.view, job, prior_pick)
            stages = len(intents)
        return stage, job, stages, destinations

    def _start_goal(self, cmd: Control, preview: bool) -> None:
        goal, color, support, point = self._intent(cmd)
        continuing = cmd.action == "resume" or cmd.goal == "resume"
        stage, job, stages, destinations = self._compile_goal(
            goal, color, support, point, continuing=continuing
        )
        if cmd.after and (not preview or continuing or goal != "swap"):
            raise ValueError("Only a new exchange preview can queue follow-up goals.")
        if not continuing:
            for item in cmd.after:
                item.validate_relation()
            self.remaining_goals = cmd.after.copy()
            self.completed_goals = []
        self.destinations = destinations
        self.requested_goal = goal
        self.requested_object = color
        self.requested_support = support
        self.requested_point = point
        self.stage = 1
        self.stages = stages
        if not preview or not continuing:
            self.stalled_pick = None
            self.interrupted_phase = None
        if not preview:
            self.occluded_pick = None
            self.recovery = None
        self.missing_grip_since = None
        self.manual = (
            cmd.source == "model"
            or bool(self.stalled_pick)
            or (preview and cmd.manual_confirmation)
        )
        self.plan_id += 1
        self.phase_id = 0
        self.job = job
        self.inspection_job = None
        self.step_index = 0
        self.goal, self.color, self.support, self.point = (
            stage.goal,
            stage.object_color,
            stage.support_color,
            stage.point,
        )
        self.revision += 1
        self.checks = {}
        self.fault = ""
        self.alerts = 0
        if preview:
            self.status = "preview"
            self.event(
                "preview",
                self.goal,
                requested_goal=goal,
                object=self.color,
                support=self.support,
                recovery=self.recovery,
                after=[item.model_dump() for item in self.remaining_goals],
                alternate_approach=bool(self.stalled_pick),
            )
        else:
            self.camera.frozen = False
            self.status = "running"
            self.task = asyncio.create_task(self._run(self.revision, self.job))
        self.show()

    def _intent(self, cmd: Control) -> tuple[str, Color, Color | None, Point | None]:
        if cmd.action == "table":
            if cmd.x is None or cmd.y is None:
                raise ValueError("Missing table position")
            return (
                "place",
                self.held_color or "red",
                None,
                self.view.from_grid(cmd.x, cmd.y),
            )
        if cmd.goal == "resume" and not (
            self.requested_goal and self.interrupted_phase
        ):
            raise ValueError("No interrupted goal. Specify a new goal.")
        if cmd.action == "resume" or cmd.goal == "resume":
            if not self.requested_goal:
                raise ValueError("No pending plan. Request a new preview.")
            return (
                self.requested_goal,
                self.requested_object,
                self.requested_support,
                self.requested_point,
            )
        if cmd.action != "select":
            goal = (
                cmd.action
                if cmd.action in {"stack", "pick", "place_on", "place", "hover"}
                else self.goal
            )
            if cmd.action == "preview":
                goal = cmd.goal or (
                    "hover" if cmd.target else self.requested_goal or "stack"
                )
            if goal in {"stack", "swap"}:
                return goal, "red", "green" if goal == "stack" else None, None
            color = cmd.object or cmd.target or self.held_color or self.color
            support = cmd.support if cmd.support is not None else self.support
            point = (
                self.view.from_grid(cmd.x, cmd.y)
                if goal == "place" and cmd.x is not None and cmd.y is not None
                else self.point
            )
            if (
                goal == "place"
                and self.requested_point is not None
                and cmd.action == "preview"
            ):
                point = self.requested_point
            return goal, color, support, point if goal == "place" else None
        if cmd.x is None or cmd.y is None:
            raise ValueError("Missing pointer position")
        for color in ("red", "green"):
            pos = self.view.project(
                self.view.green if color == "green" else self.view.red
            )
            if pos and dist(pos, (cmd.x, cmd.y)) < _PICK_RADIUS:
                return "hover", "green" if color == "green" else "red", None, None
        return "place", self.held_color or "red", None, self.view.on_table(cmd.x, cmd.y)

    def _stage_plan(self, stage: StageIntent) -> Plan:
        return plan(
            self.view,
            stage.goal,
            stage.object_color,
            stage.point,
            support=stage.support_color,
            held=self.held_color,
        )

    async def _reset(self) -> None:
        if self.lease and not await self._halt("Reset"):
            return
        await self.runtime.aclose()
        if self.runtime.close_failures:
            self.blocked = True
            raise ValueError("Simulator cleanup failed. Close this session.")
        self.revision += 1
        self.camera = LiveCamera(self.seed, self._tick, self.scene)
        self.runtime = HardwareRuntime(
            adapters=[self.camera],
            trace_dir=self.root / ("reset-" + str(self.revision)),
        )
        self.contact = False
        self.held_color = None
        self.verified_on = None
        self.requested_goal = None
        self.inspection_job = None
        self.destinations = {}
        self.interrupted_phase = None
        self.occluded_pick = None
        self.stalled_pick = None
        self.remaining_goals = []
        self.completed_goals = []
        self.recovery = None
        self.support = None
        self.fault = ""
        self.requested_object = "red"
        self.requested_support = None
        self.requested_point = None
        self.stage = self.stages = 1
        self.step_index = 0
        self.point = None
        self.color = "red"
        self.goal = self.default_goal
        self.manual = False
        self.job = None
        self.phase = "idle"
        self.status = "ready"
        self.checks = {}
        await self.connect()

    async def _run(self, rev: int, job: Plan) -> None:
        stalled = False
        try:
            lease = await self.runtime.acquire_lease(
                PANDA, owner="robo-live", run_id=_RUN
            )
            self.lease = lease.lease_id
            if rev != self.revision:
                return
            await self.runtime.arm(PANDA, lease_id=self.lease, run_id=_RUN)
            await self._perform(rev, job)
        except Exception as exc:
            stalled = isinstance(exc, _StalledMotion)
            if rev != self.revision:
                return
            self.fault = self.fault or str(exc) or type(exc).__name__
            self.event("fault", self.fault)
        if rev != self.revision:
            return
        async with self.lock:
            if rev != self.revision:
                return
            if (
                not await self._halt(self.fault or "Plan complete")
                or not self._refresh_after_stop()
            ):
                return
            if stalled:
                self._offer_alternate_approach(job)
            await self._finish_stage(job)

    def _offer_alternate_approach(self, job: Plan) -> None:
        # The adapter is already disarmed. Never try another path automatically.
        if (
            not self.destinations
            or self.contact
            or self.held_color
            or self.phase != "approach"
        ):
            return
        step = job.steps[self.step_index]
        if step.parameters.get("target_yaw_rad") != 0.0:
            return
        try:
            alternate_approach(self.view, job, job.pick)
        except ValueError:
            return
        current = self.view.object_point(job.object_color)
        if not current or dist(current, job.pick) >= _PLACE_ERROR:
            return
        self.stalled_pick = (job.object_color, job.pick)
        self.interrupted_phase = self.phase
        self.manual = True
        self.fault += " Resume to preview a perpendicular approach to the same block."

    async def _finish_stage(self, job: Plan) -> None:
        if not self.fault:
            try:
                await self._verify(
                    "stack"
                    if self.requested_goal == "stack" and job.goal == "place_on"
                    else job.goal
                )
            except Exception as exc:
                self.fault = str(exc) or type(exc).__name__
                self.event("fault", self.fault)
        if not self.fault and self.checks.get("status") == "passed":
            self._remember_verified_placement(job)
            if job.goal == "pick":
                self.held_color = job.object_color
            elif job.goal in {"place", "place_on", "stack"}:
                self.held_color = None
                self.contact = False
            if self.stage < self.stages or self.remaining_goals:
                try:
                    if self.stage < self.stages:
                        await self._continue_stages()
                    else:
                        self._continue_goals()
                except Exception as exc:
                    self.fault = str(exc) or type(exc).__name__
                    self.event("fault", self.fault)
                else:
                    return
        else:
            self.verified_on = None
            if self.contact:
                self.held_color = None
        if self.fault and self.checks.get("status") != "failed":
            self.checks = {
                "status": "failed",
                "criterion": "execution",
                "reason": self.fault,
            }
        self.status = "failed" if self.fault else self.checks.get("status", "failed")
        self.phase = "idle"
        self.inspection_job = job
        self.job = None
        self.show()
        self.event(
            "result",
            self.fault or self.status,
            checks=self.checks,
            previous_goals=self.completed_goals,
        )

    def _continue_goals(self) -> None:
        """Transition only from a verified goal with the post-stop camera frame."""
        item = self.remaining_goals[0]
        stage, job, count, destinations = self._compile_goal(
            item.action, item.object, item.support, None, continuing=False
        )
        self.event("settled", "Goal verified", checks=self.checks)
        self.completed_goals.append({
            "goal": self.requested_goal,
            "checks": self.checks,
            "frame": self.frame,
        })
        self.remaining_goals.pop(0)
        self.requested_goal = item.action
        self.requested_object = item.object
        self.requested_support = item.support
        self.requested_point = None
        self.destinations = destinations
        self.stage, self.stages = 1, count
        self._activate_next(stage, job)

    async def _continue_stages(self) -> None:
        """Reobserve and compile the remaining goal from the latest RGB-D frame."""
        if self.destinations:
            intents = table_stages(self.view, self.destinations, self.held_color)
            if not intents or (
                not self.held_color and len(intents) > self.stages - self.stage
            ):
                raise ValueError(
                    "Table arrangement changed unexpectedly. Check both measured positions."
                )
            self.stages = self.stage + len(intents)
        else:
            intents = task_stages(
                self.view,
                self.requested_goal or self.goal,
                self.requested_object,
                self.requested_point,
                support_color=self.requested_support,
                held=self.held_color,
                verified_on=self.verified_on,
            )
            if len(intents) != 1:
                raise ValueError("Scene did not clear after the verified staging move")
        self.event("settled", "Stage verified", checks=self.checks)
        self.stage += 1
        self.stages = max(self.stages, self.stage)
        stage = intents[0]
        self._activate_next(stage, self._stage_plan(stage))

    def _activate_next(self, stage: StageIntent, job: Plan) -> None:
        self.job = job
        self.goal, self.color, self.support, self.point = (
            stage.goal,
            stage.object_color,
            stage.support_color,
            stage.point,
        )
        self.step_index = 0
        self.phase = "idle"
        self.checks = {}
        self.alerts = 0
        self.fault = ""
        self.revision += 1
        self.plan_id += 1
        self.phase_id = 0
        self.camera.frozen = False
        self.status = "running"
        self.event(
            "replanned",
            "Fresh RGB-D view · next stage",
            stage=self.stage,
            stages=self.stages,
        )
        self.show()
        self.task = asyncio.create_task(self._run(self.revision, job))

    def _remember_verified_placement(self, job: Plan) -> None:
        """Keep only RGB-D-verified support relations that still describe the scene."""
        if job.goal == "pick":
            self.verified_on = None
        elif job.goal == "place":
            if self.verified_on and job.object_color in self.verified_on:
                self.verified_on = None
        elif (
            self.requested_goal == "stack"
            and self.checks.get("criterion") == "stack_objects"
        ):
            self.verified_on = ("red", "green")
        elif (
            job.goal == "place_on"
            and job.support_color
            and self.checks.get("criterion") == "observed_object_on_support"
        ):
            self.verified_on = (job.object_color, job.support_color)

    async def _perform(self, rev: int, job: Plan) -> None:
        for index, step in enumerate(job.steps):
            if rev != self.revision:
                return
            self.step_index = index
            await self._execute(step)

    async def _execute(self, step: Step) -> None:
        self.phase = step.phase
        if self.scene == "Stack":
            self.phase_id += 1
        if self.phase == "grasp":
            self.contact = True
        first_frame = self.frame
        self.event("command", self.phase, parameters=step.parameters)
        receipt = await self.runtime.execute(
            HardwareCommand(
                device_id=PANDA,
                lease_id=self.lease,
                action=step.action,
                parameters=step.parameters,
            ),
            run_id=_RUN,
        )
        if self.scene == "PickPlaceAll" and not self.camera.frozen and self.cycle % 3:
            self.capture()
        error = dist(self.view.hand, step.position) if step.position else None
        observed = self.frame > first_frame and (error is None or error < _TOLERANCE)
        self.event(
            "receipt",
            receipt.status.value,
            command=receipt.command_id,
            before=first_frame,
            error_m=error,
            observed=observed,
        )
        if receipt.status != CommandStatus.COMPLETED:
            if receipt.error and "stalled" in receipt.error:
                raise _StalledMotion(
                    f"{self.phase}: no progress toward waypoint. Check for an obstruction or unreachable target."
                )
            raise ValueError(receipt.error or "Action failed")
        if self.camera.frozen:
            return
        # A controller receipt alone cannot advance the plan. Confirm that a
        # new observation arrived and the arm actually reached the waypoint.
        if self.frame <= first_frame:
            raise ValueError("No new observation after action")
        if not observed:
            raise ValueError("Gripper missed waypoint. Check the camera.")

    async def _verify(self, goal: str) -> None:
        if goal == "reobserve" and self.job:
            p = self.view.object_point(self.job.object_color)
            passed = bool(
                p and dist(p, self.job.pick) < _PLACE_ERROR and not self.contact
            )
            self.checks = {
                "status": "passed" if passed else "failed",
                "criterion": "reobserved_target",
                "object": self.job.object_color,
                "position": p,
            }
            if not passed:
                self.fault = "Target still hidden or moved after withdrawal. Inspect the scene and reset."
        elif goal == "stack":
            report = await self.runtime.verify(
                PANDA, criterion="stack_objects", run_id=_RUN
            )
            self.checks = report.model_dump(mode="json")
        elif goal == "pick" and self.job:
            observed = self.view.object_point(
                self.job.object_color
            ) or self.view.object_near_hand(self.job.object_color)
            error = dist(self.view.hand, observed) if observed else None
            height = observed[2] - _TABLE_TOP if observed else None
            passed = (
                error is not None
                and error < _HELD_DISTANCE
                and height is not None
                and height > _PICK_VERIFIED_HEIGHT
            )
            self.checks = {
                "status": "passed" if passed else "failed",
                "criterion": "visually_held",
                "object": self.job.object_color,
                "gripper_error_m": error,
                "lift_m": height,
                "evidence": "rgbd_top_face_and_tool_pose",
            }
        elif goal == "place" and self.destinations and self.stage == self.stages:
            errors = {}
            for color, destination in self.destinations.items():
                observed = self.view.object_point(color)
                errors[color] = (
                    dist(observed[:2], destination[:2])
                    if observed and on_table(observed)
                    else None
                )
            passed = all(
                error is not None and error < _PLACE_ERROR for error in errors.values()
            )
            self.checks = {
                "status": "passed" if passed else "failed",
                "criterion": "observed_table_arrangement",
                "errors_m": errors,
                "destinations": self.destinations,
                "evidence": "rgbd_top_faces",
            }
            if not passed:
                self.fault = "Swap verification failed. Both blocks must be on the table within 25 mm of their destinations."
        elif goal == "place" and self.point and self.job:
            observed = self.view.object_point(self.job.object_color)
            error = dist(observed[:2], self.point[:2]) if observed else None
            self.checks = {
                "status": "passed"
                if error is not None and error < _PLACE_ERROR and on_table(observed)
                else "failed",
                "xy_error_m": error,
                "criterion": "observed_object_on_table",
                "object": self.job.object_color,
                "evidence": "rgbd_top_face",
            }
        elif goal in {"place_on", "stack"} and self.job and self.job.support_color:
            object_point = self.view.object_point(self.job.object_color)
            measured_support = self.view.object_point(self.job.support_color)
            # A correctly placed cube can fully hide the support's top face.
            # Keep using the last RGB-D support measurement tracked during
            # approach and lowering when the final image no longer sees it.
            support_point = measured_support or self.job.destination
            xy_error = (
                dist(object_point[:2], support_point[:2]) if object_point else None
            )
            height_delta = object_point[2] - support_point[2] if object_point else None
            passed = (
                xy_error is not None
                and xy_error < _PLACE_ERROR
                and height_delta is not None
                and _STACK_HEIGHT_MIN < height_delta < _STACK_HEIGHT_MAX
            )
            self.checks = {
                "status": "passed" if passed else "failed",
                "criterion": "observed_object_on_support",
                "object": self.job.object_color,
                "support": self.job.support_color,
                "xy_error_m": xy_error,
                "height_delta_m": height_delta,
                "evidence": "rgbd_top_faces",
                "support_measurement": (
                    "current_rgbd_top_face"
                    if measured_support
                    else "last_rgbd_top_face_before_occlusion"
                ),
            }
        elif goal == "hover" and self.job:
            p = self.job.destination
            error = dist(self.view.hand, (p[0], p[1], p[2] + 0.10))
            self.checks = {
                "status": "passed" if error < _TOLERANCE else "failed",
                "error_m": error,
                "criterion": "hover",
            }
        else:
            raise ValueError("No active plan to verify for that goal.")
        self.event("verified", self.checks["status"], checks=self.checks)

    async def close(self) -> None:
        async with self.lock:
            try:
                if (self.task and not self.task.done()) or self.lease:
                    await self._interrupt("Session closed")
            finally:
                await self.runtime.aclose()
                if self.runtime.close_failures:
                    self.event("fault", "Cleanup failed")
