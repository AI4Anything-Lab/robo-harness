"""Single-owner, interruptible Stack experiment. Only the local simulator is reachable."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable
import contextlib
from math import dist
from pathlib import Path
import time
from typing import Any, Literal

from vibe.core.hardware import CommandStatus, HardwareCommand, HardwareRuntime
from vibe.hardware_sim import MUJOCO_PANDA_DEVICE_ID as PANDA, RobosuiteSimulatorAdapter
from vibe.hardware_sim._live_plan import (
    Color,
    Control,
    Item,
    Plan,
    Point,
    Step,
    View,
    plan,
    top_face,
    tracking_error,
)
from vibe.hardware_sim._sort_plan import Pick

_RUN = "live"
_PICK_RADIUS = 0.046
_PLACE_ERROR = 0.025
_FPS = 20
_CONSECUTIVE_ALERTS = 2
_TOLERANCE = 0.015
_TABLE_TOP = 0.84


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

    def __init__(
        self,
        seed: int,
        tick: Callable[[], Awaitable[None]],
        scene: Literal["Stack", "PickPlaceAll"] = "Stack",
    ) -> None:
        super().__init__(
            task=scene,
            seed=seed,
            show_viewer=False,
            observation_mode="rgbd",
            max_control_cycles=2400,
        )
        self.tick = tick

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
        super()._step_once(action)

    async def _after_step(self) -> None:
        await self.tick()

    def capture(self) -> tuple[View, str]:
        import cv2

        cloud = self._camera_perception()
        rgb = self._camera_image()
        if rgb is None:
            raise ValueError("Missing camera image")
        ok, data = cv2.imencode(
            ".jpg",
            rgb[:, :, ::-1],
            [cv2.IMWRITE_JPEG_QUALITY, 58 if self._task == "PickPlaceAll" else 82],
        )
        if not ok:
            raise ValueError("Camera encoder failed")
        import numpy as np

        view = View(
            top_face(cloud),
            top_face(self._support_perception) if self._task == "Stack" else None,
            self._end_effector_position(),
            np.asarray(cloud["intrinsics"]),
            np.asarray(cloud["camera_to_world"]),
            rgb.shape[0],
        )
        return view, base64.b64encode(data).decode("ascii")


class LiveStack:
    """One simulator instance, one control stream and a bounded frame history on disk."""

    scene: Literal["Stack", "PickPlaceAll"] = "Stack"
    default_goal = "stack"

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
        self.point: Point | None = None
        self.task: asyncio.Task[None] | None = None
        self.job: Plan | None = None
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
            point=self.view.project(self.point),
            path=self.job.path(self.view) if self.job else [],
            checks=self.checks,
            goal=self.goal,
            locked=self.blocked or self.contact,
            manual=self.manual,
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

    async def _interrupt(self, reason: str) -> None:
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
        if ok:
            self.capture()

    def _current_revision(self, cmd: Control) -> bool:
        return cmd.revision == self.revision

    async def control(self, cmd: Control) -> None:
        async with self.lock:
            if cmd.action == "note":
                self.event("note", cmd.text, source=cmd.source)
                return
            if cmd.action != "stop" and not self._current_revision(cmd):
                self.event("rejected", "Expired instruction")
                return
            if cmd.source == "model" and (
                cmd.action not in {"preview", "select", "propose", "stop"}
                or (cmd.action != "stop" and cmd.frame is None)
            ):
                self.event(
                    "rejected", "Models can only propose a plan from a measured frame"
                )
                return
            if (
                self.manual
                and cmd.source != "button"
                and cmd.action in {"stack", "hover", "place", "resume"}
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
                await self._apply(cmd)
            except ValueError as exc:
                self.event("rejected", str(exc))
                self.show()

    async def _apply(self, cmd: Control) -> None:
        if cmd.action == "stop":
            await self._interrupt("Operator stop")
            return
        if self.blocked:
            raise ValueError("Stop unconfirmed. Close this session.")
        if cmd.action == "verify":
            if self.status == "running":
                raise ValueError("Wait for motion to end")
            await self._verify("stack")
            self.show()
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
        if self.contact and not preview:
            raise ValueError("Grip attempted. Reset before another run.")
        goal, color, point = self._intent(cmd)
        job = plan(self.view, goal, color, point)
        self.manual = cmd.source == "model"
        self.plan_id += 1
        self.phase_id = 0
        self.job = job
        self.step_index = 0
        self.goal, self.color, self.point = goal, color, point
        self.revision += 1
        self.checks = {}
        self.fault = ""
        self.alerts = 0
        if preview:
            self.status = "preview"
            self.event("preview", self.goal)
        else:
            self.camera.frozen = False
            self.status = "running"
            self.task = asyncio.create_task(self._run(self.revision, self.job))
        self.show()

    def _intent(self, cmd: Control) -> tuple[str, Color, Point | None]:
        if cmd.action == "table":
            if cmd.x is None or cmd.y is None:
                raise ValueError("Missing table position")
            return "place", "red", self.view.from_grid(cmd.x, cmd.y)
        if cmd.action != "select":
            goal = (
                cmd.action if cmd.action in {"stack", "place", "hover"} else self.goal
            )
            if cmd.action == "preview":
                goal = cmd.goal or ("hover" if cmd.target else self.goal)
            color = cmd.target or self.color
            return (
                goal,
                color if goal == "hover" else "red",
                self.point if goal == "place" else None,
            )
        if cmd.x is None or cmd.y is None:
            raise ValueError("Missing pointer position")
        for color in ("red", "green"):
            pos = self.view.project(
                self.view.green if color == "green" else self.view.red
            )
            if pos and dist(pos, (cmd.x, cmd.y)) < _PICK_RADIUS:
                return "hover", "green" if color == "green" else "red", None
        return "place", "red", self.view.on_table(cmd.x, cmd.y)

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
            if rev != self.revision:
                return
            self.fault = self.fault or str(exc) or type(exc).__name__
            self.event("fault", self.fault)
        if rev != self.revision:
            return
        async with self.lock:
            if rev != self.revision:
                return
            if await self._halt(self.fault or "Plan complete"):
                self.view, self.image = self.camera.capture()
                self.frame += 1
                if not self.fault:
                    try:
                        await self._verify(job.goal)
                    except Exception as exc:
                        self.fault = str(exc)
                        self.event("fault", self.fault)
                self.status = (
                    "failed" if self.fault else self.checks.get("status", "failed")
                )
                self.phase = "idle"
                self.job = None
                self.show()
                self.event("result", self.fault or self.status, checks=self.checks)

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
        if goal == "stack":
            report = await self.runtime.verify(
                PANDA, criterion="stack_objects", run_id=_RUN
            )
            self.checks = report.model_dump(mode="json")
        elif goal == "place" and self.point:
            error = dist(self.view.red[:2], self.point[:2]) if self.view.red else None
            self.checks = {
                "status": "passed"
                if error is not None
                and error < _PLACE_ERROR
                and self.view.red
                and abs(self.view.red[2] - _TABLE_TOP) < _TOLERANCE
                else "failed",
                "xy_error_m": error,
                "criterion": "red_on_table",
            }
        elif goal == "hover" and self.job:
            p = self.job.destination
            error = dist(self.view.hand, (p[0], p[1], p[2] + 0.10))
            self.checks = {
                "status": "passed" if error < _TOLERANCE else "failed",
                "error_m": error,
                "criterion": "hover",
            }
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
