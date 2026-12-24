from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
from typing import Any

from pydantic import ValidationError
import pytest

from vibe.hardware_sim._live_plan import (
    Control,
    authorized_local_command,
    plan,
    tracking_error,
)
from vibe.hardware_sim.live import LiveStack


@pytest.fixture
def rendering(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    pytest.importorskip("robosuite")


@pytest.mark.parametrize(
    "data",
    [
        {"action": "move_to"},
        {"action": "stack", "device_id": "other"},
        {"action": "select", "x": float("nan")},
        {"action": "preview", "target": "blue"},
        {"action": "select", "y": 1.2},
    ],
)
def test_narrow_live_protocol(data):
    with pytest.raises(ValidationError):
        Control.model_validate({"revision": 0, **data})


def test_pick_plan_holds_object_after_verified_lift():
    from vibe.hardware_sim._live_plan import View

    view = View(
        red=(0.0, 0.0, 0.84),
        green=(0.12, 0.0, 0.84),
        hand=(0.0, 0.0, 1.15),
        intrinsics=None,
        pose=None,
        size=512,
    )
    job = plan(view, "pick", "red", None)
    assert [step.phase for step in job.steps] == [
        "open",
        "approach",
        "descend",
        "grasp",
        "lift",
    ]


def test_transfer_plan_uses_requested_object_and_support():
    from vibe.hardware_sim._live_plan import View

    red = (0.0, 0.0, 0.84)
    green = (0.12, 0.0, 0.84)
    view = View(
        red=red,
        green=green,
        hand=(0.0, 0.0, 1.15),
        intrinsics=None,
        pose=None,
        size=512,
    )
    job = plan(view, "place_on", "green", None, support="red")
    assert job.pick == green
    assert job.destination == red


def test_stage_compiler_moves_only_the_observed_occluder():
    from vibe.hardware_sim._live_plan import View, task_stages

    view = View(
        red=(0.0, 0.0, 0.89),
        green=(0.0, 0.0, 0.84),
        hand=(0.2, 0.2, 1.1),
        intrinsics=None,
        pose=None,
        size=512,
    )
    # The upper red block is directly graspable. The lower green block is
    # blocked by red, so move red to a measured clear table point first.
    assert [s.goal for s in task_stages(view, "pick", "red")] == ["pick"]
    pick_green = task_stages(view, "pick", "green")
    assert [s.goal for s in pick_green] == ["place", "pick"]
    assert pick_green[0].object_color == "red" and pick_green[0].point
    reverse_stack = task_stages(view, "place_on", "green", support_color="red")
    assert [s.goal for s in reverse_stack] == ["place", "place_on"]
    assert reverse_stack[0].object_color == "red"
    assert reverse_stack[1].object_color == "green"
    assert reverse_stack[1].support_color == "red"


def test_stage_compiler_uses_only_a_verified_relation_when_support_is_occluded():
    from vibe.hardware_sim._live_plan import View, task_stages

    # The preceding RGB-D-verified placement established red on green. The
    # upper red cube now hides green, so reverse stacking first moves red clear.
    view = View(
        red=(0.0, 0.0, 0.89),
        green=None,
        hand=(0.2, 0.2, 1.1),
        intrinsics=None,
        pose=None,
        size=512,
    )
    stages = task_stages(
        view, "place_on", "green", support_color="red", verified_on=("red", "green")
    )
    assert [stage.goal for stage in stages] == ["place", "place_on"]
    assert stages[0].object_color == "red" and stages[0].point
    assert stages[1].object_color == "green" and stages[1].support_color == "red"

    # Without a verified scene relation, a hidden target remains ambiguous.
    with pytest.raises(ValueError, match="not clearly visible"):
        task_stages(view, "place_on", "green", support_color="red")


@pytest.mark.asyncio
async def test_preview_interrupt_and_fresh_replan(tmp_path: Path, rendering):
    history: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 1203, history.append, pace=False)
    try:
        await sim.connect()
        await sim.control(Control(action="preview", revision=0))
        assert history[-1]["path"] and sim.cycle == 0
        assert not any(e["kind"] == "command" for e in history)
        await sim.control(Control(action="resume", revision=0))
        assert history[-1]["kind"] == "rejected" and not sim.lease
        await sim.control(Control(action="resume", revision=sim.revision))
        while sim.cycle < 25 and sim.task and not sim.task.done():
            await asyncio.sleep(0)
        assert sim.cycle == 25
        original = sim.job
        await sim.control(Control(action="stop", revision=0))
        assert not sim.lease and sim.status == "stopped"
        assert history[-2]["acknowledged"] and history[-2]["cycle"] == 25
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task and sim.job and original and sim.job.pick != original.pick
        await sim.task
        assert sim.status == "passed" and sim.checks["checks"][1]["observed"] >= 20
        assert [e["kind"] for e in history[-4:]] == [
            "stopped",
            "verified",
            "frame",
            "result",
        ]
        await sim.control(Control(action="resume", revision=sim.revision))
        assert history[-2]["kind"] == "rejected"
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_pick_holds_then_place_on_observed_support(tmp_path: Path, rendering):
    events: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 2025, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(
                action="preview",
                goal="pick",
                object="red",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert sim.job is not None
        job = sim.job
        assert [step.phase for step in job.steps] == [
            "open",
            "approach",
            "descend",
            "grasp",
            "lift",
        ]
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "passed", sim.fault or sim.checks
        assert sim.held_color == "red" and sim.contact
        assert sim.checks["criterion"] == "visually_held"
        assert sim.checks["evidence"] == "rgbd_top_face_and_tool_pose"
        assert sim.view.object_point("red") is not None

        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="green",
                support="red",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert events[-2]["kind"] == "rejected"
        assert "holding red" in events[-2]["text"]
        assert sim.held_color == "red"

        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="red",
                support="green",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert sim.job is not None
        job = sim.job
        assert job.held and job.support_color == "green"
        assert "grasp" not in [step.phase for step in job.steps]
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "passed", sim.fault or sim.checks
        assert sim.held_color is None and not sim.contact
        assert sim.checks["criterion"] == "observed_object_on_support"
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(180)
async def test_reverse_stack_reobserves_after_moving_blocker(tmp_path: Path, rendering):
    events: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="red",
                support="green",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "passed", sim.fault or sim.checks
        assert sim.checks["criterion"] == "observed_object_on_support"
        assert sim.verified_on == ("red", "green")

        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="green",
                support="red",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert sim.stages == 2
        assert sim.goal == "place" and sim.color == "red"
        assert sim.point is not None
        await sim.control(Control(action="resume", revision=sim.revision))
        while sim.task and not sim.task.done():
            await sim.task
            if sim.task and not sim.task.done():
                await asyncio.sleep(0)
        assert sim.status == "passed", sim.fault or sim.checks
        assert sim.stage == 2 and sim.stages == 2
        assert sim.checks["criterion"] == "observed_object_on_support"
        assert sim.checks["object"] == "green" and sim.checks["support"] == "red"
        assert sim.verified_on == ("green", "red")
        assert [e["kind"] for e in events].count("replanned") == 1
        assert all(e.get("evidence") != "simulator_truth" for e in events)

        # The reverse stack now hides red beneath green. Pick red by moving
        # the verified occluder aside, then reobserving before grasping.
        await sim.control(
            Control(
                action="preview",
                goal="pick",
                object="red",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert sim.stages == 2 and sim.goal == "place" and sim.color == "green"
        first = len(events)
        await sim.control(Control(action="resume", revision=sim.revision))
        while sim.task and not sim.task.done():
            await sim.task
            if sim.task and not sim.task.done():
                await asyncio.sleep(0)
        phases = [
            (event["stage"], event["cycle"], event["text"])
            for event in events[first:]
            if event["kind"] in {"command", "verified", "replanned", "fault"}
        ]
        assert sim.status == "passed", (sim.fault or sim.checks, phases)
        assert [stage for stage, _, phase in phases if phase == "descend"] == [1, 2]
        assert any(
            event["kind"] == "frame"
            and event["stage"] == 2
            and event["phase"] == "idle"
            and event["object"] == "red"
            and event["targets"]["red"] is not None
            for event in events[first:]
        )
        assert sim.stage == 2 and sim.held_color == "red"
        assert sim.verified_on is None
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_pointing_round_trip_and_table_placement(tmp_path: Path, rendering):
    sim = LiveStack(tmp_path, 2025, lambda e: None, pace=False)
    try:
        await sim.connect()
        point = (0.12, -0.12, 0.8)
        pixel = sim.view.project(point)
        assert pixel
        x, y = pixel
        await sim.control(Control(action="select", revision=0, x=x, y=y, frame=0))
        assert sim.point is None
        await sim.control(
            Control(action="select", revision=0, x=x, y=y, frame=sim.frame)
        )
        assert sim.point == pytest.approx(point) and sim.goal == "place"
        # Picking the same destination in the top view must match the calibrated camera.
        await sim.control(
            Control(
                action="table", frame=sim.frame, revision=sim.revision, x=5 / 6, y=1 / 6
            )
        )
        assert sim.point == pytest.approx(point) and sim.cycle == 0
        prior = sim.revision
        await sim.control(Control(action="table", frame=0, revision=prior, x=1, y=0))
        assert sim.revision == prior and sim.point == pytest.approx(point)
        assert sim.view.green
        with pytest.raises(ValueError, match="clear spot"):
            sim.view.clear_point(*sim.view.green[:2])
        await sim.control(Control(action="place", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "passed" and sim.checks["xy_error_m"] < 0.025
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_hover_is_not_a_stack_and_lost_target_halts(
    tmp_path: Path, rendering, monkeypatch: pytest.MonkeyPatch
):
    sim = LiveStack(tmp_path, 1203, lambda e: None, pace=False)
    try:
        await sim.connect()
        view = sim.view
        job = plan(view, "stack", "red", None)
        assert tracking_error(job, "approach", replace(view, red=(0.17, 0, 0.84)))
        assert tracking_error(job, "transfer", replace(view, hand=(1, 1, 1)))
        assert tracking_error(job, "open", replace(view, hand=(1, 1, 1), green=None))
        await sim.control(Control(action="hover", target="green", revision=0))
        assert sim.task
        await sim.task
        assert sim.status == "passed"
        await sim.control(Control(action="verify", revision=sim.revision))
        assert sim.checks["status"] == "passed" and sim.checks["criterion"] == "hover"
        await sim.control(Control(action="reset", revision=sim.revision))
        capture = sim.camera.capture

        def hidden():
            seen, image = capture()
            return replace(seen, red=None, hand=(0, 0, 1.2)), image

        monkeypatch.setattr(sim.camera, "capture", hidden)
        sim.verified_on = ("red", "green")
        await sim.control(Control(action="stack", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "failed" and "Lost sight" in sim.fault and not sim.lease
        assert sim.verified_on is None
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_missing_ack_never_rearms(
    tmp_path: Path, rendering, monkeypatch: pytest.MonkeyPatch
):
    sim = LiveStack(tmp_path, 1203, lambda e: None, pace=False)
    try:
        await sim.connect()

        async def absent(*args, **kwargs):
            raise TimeoutError

        monkeypatch.setattr(sim.runtime, "stop", absent)
        await sim.control(Control(action="stop", revision=0))
        assert sim.blocked and sim.status == "unconfirmed"
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task is None and not sim.lease
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["stale", "missed"])
async def test_completed_receipt_cannot_override_observation(
    tmp_path: Path, rendering, monkeypatch: pytest.MonkeyPatch, problem: str
):
    history: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 1203, history.append, pace=False)
    try:
        await sim.connect()
        execute = sim.runtime.execute

        async def disturb(*args, **kwargs):
            before = sim.frame
            receipt = await execute(*args, **kwargs)
            if sim.phase == "approach":
                if problem == "stale":
                    sim.frame = before
                else:
                    sim.view = replace(sim.view, hand=(0, 0, 1.3))
            return receipt

        monkeypatch.setattr(sim.runtime, "execute", disturb)
        await sim.control(Control(action="stack", revision=0))
        assert sim.task
        await sim.task
        assert sim.status == "failed" and not sim.lease
        assert [e["phase"] for e in history if e["kind"] == "command"] == [
            "open",
            "approach",
        ]
        assert ("observation" if problem == "stale" else "waypoint") in sim.fault
        receipts = [e for e in history if e["kind"] == "receipt"]
        assert [e["observed"] for e in receipts] == [True, False]
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_idle_stop_does_not_advance_fresh_scene(tmp_path: Path, rendering):
    events: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        before = sim.camera.display_simulation().data.time
        await sim.control(Control(action="stop", revision=sim.revision))
        assert sim.camera.display_simulation().data.time == before
        assert sim.status == "stopped" and sim.cycle == 0
        assert any(e["kind"] == "stopped" and e["acknowledged"] for e in events)
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(40)
async def test_ready_controller_needs_no_first_step_compilation(
    tmp_path: Path, rendering
):
    """First control input must yield to Stop, even with an empty JIT cache."""
    from robosuite.utils import control_utils, transform_utils

    sim = LiveStack(tmp_path, 1203, lambda _: None, pace=True)
    try:
        await sim.connect()
        assert (
            sim.cycle == 0
            and not sim.lease
            and sim.camera.display_simulation().data.time == 0
        )
        functions = (
            control_utils.orientation_error,
            control_utils.opspace_matrices,
            control_utils.nullspace_torques,
            transform_utils.mat2quat,
            transform_utils.quat2mat,
        )

        def signatures() -> dict[str, tuple[Any, ...]]:
            return {
                fn.__name__: tuple(getattr(fn, "signatures", ())) for fn in functions
            }

        ready = signatures()
        await sim.control(Control(action="stack", revision=0))
        while sim.cycle == 0 and sim.task and not sim.task.done():
            await asyncio.sleep(0.005)
        assert sim.cycle > 0
        await sim.control(Control(action="stop", revision=0))
        assert sim.status == "stopped" and not sim.lease
        assert signatures() == ready
    finally:
        await sim.close()


async def _run_preview(sim: LiveStack, **fields: Any) -> None:
    prior = sim.plan_id
    await sim.control(
        Control(
            action="preview",
            source="model",
            revision=sim.revision,
            frame=sim.frame,
            **fields,
        )
    )
    assert sim.status == "preview" and sim.plan_id > prior, sim.fault
    await sim.control(Control(action="resume", revision=sim.revision))
    while sim.task and not sim.task.done():
        await sim.task
    assert sim.status == "passed", sim.fault or sim.checks
    assert sim.checks["status"] == "passed" and not sim.lease


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_split_green_transfer_and_reverse(tmp_path: Path, rendering):
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        await _run_preview(sim, goal="pick", object="green")
        assert sim.held_color == "green"
        await _run_preview(sim, goal="place_on", object="green", support="red")
        assert sim.verified_on == ("green", "red")
        await _run_preview(sim, goal="place_on", object="red", support="green")
        assert sim.verified_on == ("red", "green")
        await _run_preview(sim, goal="pick", object="red")
        assert sim.held_color == "red"
        await sim.control(Control(action="pick", object="green", revision=sim.revision))
        assert sim.status == "rejected" and not sim.checks
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_swap_requires_both_initial_table_positions(tmp_path: Path, rendering):
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        start = sim.view
        await _run_preview(sim, goal="swap")
        assert sim.checks["criterion"] == "observed_table_arrangement"
        assert sim.view.red and sim.view.green and start.red and start.green
        assert sim.view.red[:2] == pytest.approx(start.green[:2], abs=0.025)
        assert sim.view.green[:2] == pytest.approx(start.red[:2], abs=0.025)
        assert sum(e["kind"] == "replanned" for e in events) == 2
        assert all(
            e["goal"] == "place"
            for e in events
            if e["kind"] == "frame" and e["status"] == "running"
        )
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_stop_at_grasp_requires_confirmed_vertical_lift(
    tmp_path: Path, rendering
):
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(
                action="place_on", object="red", support="green", revision=sim.revision
            )
        )
        while sim.cycle < 67 and sim.task and not sim.task.done():
            await asyncio.sleep(0)
        assert sim.phase == "grasp"
        await sim.control(Control(action="stop", revision=0))
        assert events[-1]["interrupted_phase"] == "grasp" and not events[-1]["locked"]
        assert not sim.lease and sim.status == "stopped"
        index = len(events)
        await _run_preview(sim, goal="resume")
        assert sim.verified_on == ("red", "green")
        assert [e["phase"] for e in events[index:] if e["kind"] == "command"][
            0
        ] == "lift"
        assert any(
            e["kind"] == "verified" and e["checks"]["criterion"] == "visually_held"
            for e in events[index:]
        )
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["moving", "stalled", "stop"])
async def test_live_progress_overrides_only_fixed_budgets(
    tmp_path: Path, mode: str, monkeypatch: pytest.MonkeyPatch
):
    from vibe.hardware_sim.models import TargetMoveParameters

    sim = LiveStack(tmp_path, 1203, lambda _: None, pace=False)
    camera = sim.camera
    camera._control_cycles_used = 2399
    camera._armed = True
    cycles = 0

    def position():
        return (0.0 if mode == "stalled" else cycles * 0.0001, 0.0, 0.9)

    def step(action):
        nonlocal cycles
        cycles += 1
        camera._control_cycles_used += 1
        if mode == "stop" and cycles == 170:
            camera._stopped = True

    async def tick():
        await asyncio.sleep(0)

    camera._stopped = False
    monkeypatch.setattr(camera, "_end_effector_position", position)
    monkeypatch.setattr(camera, "_world_delta_action", lambda e: e)
    monkeypatch.setattr(camera, "_step_once", step)
    monkeypatch.setattr(camera, "_after_step", tick)
    try:
        motion = camera._move_to(
            TargetMoveParameters(target_xyz=(0.055, 0, 0.9), settle_steps=3)
        )
        if mode == "stop":
            with pytest.raises(asyncio.CancelledError):
                await motion
            assert cycles == 170 and not camera._armed
        else:
            report = await motion
            if mode == "moving":
                assert report.reached and cycles > 400
            else:
                assert report.reason == "stalled" and not camera._armed
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_mujoco_table_obstructs_live_motion(tmp_path: Path, rendering):
    from vibe.hardware_sim.live import PANDA
    from vibe.hardware_sim.models import TargetMoveParameters

    sim = LiveStack(tmp_path, 1203, lambda _: None, pace=False)
    try:
        await sim.connect()
        lease = await sim.runtime.acquire_lease(PANDA, owner="robo-live", run_id="live")
        sim.lease = lease.lease_id
        await sim.runtime.arm(PANDA, lease_id=sim.lease, run_id="live")
        x, y, _ = sim.view.hand
        report = await sim.camera._move_to(
            TargetMoveParameters(target_xyz=(x, y, 0.70))
        )
        assert report.reason == "stalled" and not sim.camera._armed
        assert report.error_max_m > 0.05
        await sim.control(Control(action="stop", revision=sim.revision))
        assert not sim.lease and sim.status == "stopped"
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_correction_discards_original_before_post_stop_frame(
    tmp_path: Path, rendering
):
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(action="place_on", object="red", support="green", revision=0)
        )
        while sim.cycle < 16 and sim.task and not sim.task.done():
            await asyncio.sleep(0)
        await sim.control(Control(action="stop", correction=True, revision=0))
        ack = next(i for i, e in enumerate(events) if e["kind"] == "stopped")
        frame = events[ack + 1]
        assert frame["kind"] == "frame" and frame["frame"] > events[ack]["frame"]
        assert (
            frame["requested_goal"] is None
            and not frame["checks"]
            and not frame["path"]
        )
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.status == "rejected" and not sim.lease
        await _run_preview(sim, goal="place_on", object="green", support="red")
        assert sim.verified_on == ("green", "red")
        cycles = sim.cycle
        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="green",
                support="red",
                revision=sim.revision,
            )
        )
        assert sim.status == "rejected" and not sim.checks and sim.cycle == cycles
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_interactive_lost_response_disarms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from vibe.hardware_sim.models import TargetMoveParameters

    sim = LiveStack(tmp_path, 1203, lambda _: None, pace=False)
    camera = sim.camera
    camera._armed = True
    camera._stopped = False

    async def missing():
        await asyncio.Event().wait()

    monkeypatch.setattr(camera, "_end_effector_position", lambda: (0, 0, 0.9))
    monkeypatch.setattr(camera, "_world_delta_action", lambda e: e)
    monkeypatch.setattr(camera, "_step_once", lambda _: None)
    monkeypatch.setattr(camera, "_after_step", missing)
    try:
        report = await camera._move_to(
            TargetMoveParameters(target_xyz=(0.055, 0, 0.9), timeout_seconds=0.05)
        )
        assert report.reason == "observation_timeout" and not camera._armed
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_return_swap_reaches_both_original_positions(tmp_path: Path, rendering):
    from math import dist

    sim = LiveStack(tmp_path, 1208, lambda _: None, pace=False)
    try:
        await sim.connect()
        start = sim.view
        await _run_preview(sim, goal="swap")
        await _run_preview(sim, goal="swap")
        assert sim.view.red and sim.view.green and start.red and start.green
        assert dist(sim.view.red[:2], start.red[:2]) < 0.025
        assert dist(sim.view.green[:2], start.green[:2]) < 0.025
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_swap_then_stack_needs_two_verified_goals(tmp_path: Path, rendering):
    events = []
    sim = LiveStack(tmp_path, 1213, events.append, pace=False)
    try:
        await sim.connect()
        await _run_preview(
            sim,
            goal="swap",
            after=[{"action": "place_on", "object": "red", "support": "green"}],
        )
        results = [e for e in events if e["kind"] == "result"]
        assert len(results) == 1 and results[0]["goal_index"] == 2
        assert (
            results[0]["previous_goals"][0]["checks"]["criterion"]
            == "observed_table_arrangement"
        )
        assert sim.verified_on == ("red", "green")
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(80)
async def test_correct_occluded_descent_reobserves_before_grasp(
    tmp_path: Path, rendering
):
    events = []
    sim = LiveStack(tmp_path, 2025, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(action="place_on", object="green", support="red", revision=0)
        )
        while sim.cycle < 50 and sim.task and not sim.task.done():
            await asyncio.sleep(0)
        await sim.control(Control(action="stop", correction=True, revision=0))
        assert sim.view.green is None and sim.occluded_pick and not sim.lease
        before = len(events)
        await _run_preview(sim, goal="pick", object="green")
        assert sim.held_color == "green" and not sim.verified_on
        assert [e["phase"] for e in events[before:] if e["kind"] == "command"][
            0
        ] == "withdraw"
        assert [
            e["checks"]["criterion"] for e in events[before:] if e["kind"] == "verified"
        ] == ["reobserved_target", "visually_held"]
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(120)
async def test_stalled_exchange_requires_new_preview_before_alternate_grasp(
    tmp_path: Path, rendering, monkeypatch: pytest.MonkeyPatch
):
    """Force the old corner route. Only the path choice is stubbed, physics stays live."""
    from math import dist

    from vibe.hardware_sim._live_plan import View

    original = View.staging_point
    monkeypatch.setattr(View, "staging_point", lambda view, **kwargs: original(view))
    started = time.monotonic()

    def checkpoint(name: str) -> None:
        print(
            f"{name} at cycle {sim.cycle} after {time.monotonic() - started:.3f}s",
            flush=True,
        )

    sim = LiveStack(tmp_path, 1208, lambda _: None, pace=False)
    try:
        await sim.connect()
        start = sim.view
        await _run_preview(sim, goal="swap")
        checkpoint("exchange verified")
        await sim.control(
            Control(
                action="preview",
                goal="swap",
                source="model",
                frame=sim.frame,
                revision=sim.revision,
            )
        )
        await sim.control(Control(action="resume", revision=sim.revision))
        while sim.task and not sim.task.done():
            await sim.task
        assert sim.status == "failed" and sim.stalled_pick and not sim.lease
        assert sim.camera.frozen and not sim.camera._armed
        assert sim.interrupted_phase == "approach" and sim.color == "green"
        before = sim.cycle
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.status == "rejected" and sim.cycle == before
        checkpoint("stall and stale resume rejected")
        await _run_preview(sim, goal="resume")
        checkpoint("recovery verified")
        assert not sim.stalled_pick and not sim.held_color
        assert start.red and start.green and sim.view.red and sim.view.green
        assert dist(start.red[:2], sim.view.red[:2]) < 0.025
        assert dist(start.green[:2], sim.view.green[:2]) < 0.025
    finally:
        checkpoint("closing")
        await sim.close()
        checkpoint("closed")


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_withdrawn_preview_cannot_resume_or_reappear(tmp_path: Path, rendering):
    from vibe.hardware_sim._live_plan import Color

    events = []
    sim = LiveStack(tmp_path, 1213, events.append, pace=False)
    try:
        await sim.connect()
        start = sim.view
        pairs: tuple[tuple[Color, Color], ...] = (("red", "green"), ("green", "red"))
        proposals: list[Control] = []
        for color, support in pairs:
            proposal = Control(
                action="preview",
                goal="place_on",
                source="model",
                object=color,
                support=support,
                frame=sim.frame,
                revision=sim.revision,
            )
            proposals.append(proposal)
            await sim.control(proposal)
            assert sim.status == "preview" and sim.color == color
        old = Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
        await sim.control(
            Control(
                action="cancel_preview",
                source="text",
                frame=sim.frame,
                revision=sim.revision,
            )
        )
        assert (
            sim.status == "cancelled"
            and old.plan_id is not None
            and sim.plan_id > old.plan_id
        )
        assert not sim.job and not sim.requested_goal and not sim.remaining_goals
        assert not events[-1]["path"] and events[-1]["manual"]
        for cmd in (old, *proposals, Control(action="resume", revision=sim.revision)):
            await sim.control(cmd)
            assert events[-1]["kind"] == "rejected"
        assert sim.view == start and sim.cycle == 0 and not sim.lease
        await sim.control(
            Control(
                action="preview",
                goal="pick",
                object="green",
                source="model",
                frame=sim.frame,
                revision=sim.revision,
            )
        )
        assert sim.status == "preview"
        await sim.control(old.model_copy(update={"revision": sim.revision}))
        assert events[-1]["kind"] == "rejected" and sim.status == "preview"
        assert not any(evt["kind"] == "command" for evt in events)
        await sim.control(
            Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
        )
        while sim.task and not sim.task.done():
            await sim.task
        assert sim.status == "passed" and sim.held_color == "green"
        at = sim.cycle
        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="green",
                support="red",
                source="model",
                frame=sim.frame,
                revision=sim.revision,
            )
        )
        assert sim.status == "preview"
        await sim.control(
            Control(
                action="cancel_preview",
                source="voice",
                revision=sim.revision,
                frame=sim.frame,
            )
        )
        assert (
            sim.status == "cancelled" and sim.held_color == "green" and sim.cycle == at
        )
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_cancellation_follows_in_flight_preview_on_same_frame(
    tmp_path: Path, rendering
):
    from vibe.hardware_sim._live_plan import FollowGoal

    events = []
    sim = LiveStack(tmp_path, 1213, events.append, pace=False)
    try:
        await sim.connect()
        withdrawal = Control(
            action="cancel_preview",
            source="text",
            frame=sim.frame,
            revision=sim.revision,
        )
        await sim.control(
            Control(
                action="preview",
                source="model",
                goal="swap",
                frame=sim.frame,
                revision=sim.revision,
                after=[FollowGoal(action="pick", object="red")],
            )
        )
        assert sim.status == "preview" and sim.destinations and sim.remaining_goals
        await sim.control(withdrawal)
        assert sim.status == "cancelled" and sim.cycle == 0
        assert (
            not sim.destinations and not sim.remaining_goals and not sim.requested_goal
        )
        await sim.control(
            Control(action="preview", goal="resume", revision=sim.revision)
        )
        assert sim.status == "rejected" and not sim.job
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_local_form_authorization(tmp_path: Path, rendering):
    """Feed the real browser packets into a fresh simulator, including stale Run."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Studio form needs Node.js")
    form = Path(__file__).parents[1] / "cli" / "robo" / "live-form.cjs"
    denied = [
        "不要拿起红块",
        "Don't pick up the red block",
        "别拿起2号",
        "不要把红块放到绿块上",
        "Do not stack red on green",
        "拿起红块吗？",
        "Can you pick up block 2?",
        "Preview without picking up red",
    ]
    rows = [
        {"text": text, "planOnly": mode} for text in denied for mode in (False, True)
    ]
    rows.extend([
        {"text": "Preview picking up block 2 without executing"},
        {"text": "别拿起2号", "status": "preview", "revision": 1},
        {"text": "拿起1号并保持"},
        {"text": "停！", "status": "running", "revision": 3},
    ])
    result = subprocess.run(
        [node, str(form)],
        input=json.dumps(rows),
        capture_output=True,
        text=True,
        check=True,
    )
    *refused, preview, cancel, pick, stop = json.loads(result.stdout)
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        for packets in refused:
            assert packets and all(packet["action"] == "note" for packet in packets)
            for packet in packets:
                await sim.control(Control.model_validate(packet))
        assert sim.cycle == sim.plan_id == 0 and not sim.job
        for source in ("voice", "text", "realtime"):
            for action, fields in [
                ("pick", {"object": "red", "text": "不要拿起红块"}),
                ("preview", {"goal": "pick", "object": "green", "text": "别拿起2号"}),
                (
                    "place_on",
                    {
                        "object": "red",
                        "support": "green",
                        "text": "不要把红块放到绿块上",
                    },
                ),
                ("pick", {"object": "green", "text": "pick up red"}),
                ("pick", {"object": "green", "text": "Preview picking up block 2"}),
                ("resume", {"text": "do not run"}),
            ]:
                await sim.control(
                    Control.model_validate(
                        dict(source=source, action=action, revision=0, **fields)
                    )
                )
                assert events[-1]["kind"] == "rejected"
        assert not sim.job and sim.cycle == sim.plan_id == 0
        for packet in preview:
            await sim.control(Control.model_validate(packet))
        assert sim.status == "preview" and sim.goal == "pick" and sim.color == "green"
        stale = Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
        for packet in cancel:
            await sim.control(Control.model_validate(packet))
        await sim.control(stale)
        assert events[-1]["kind"] == "rejected" and sim.status == "cancelled"
        assert sim.cycle == 0 and not sim.job
        # Use another fresh scene to exercise direct execution with plan-only off.
    finally:
        await sim.close()
    sim = LiveStack(tmp_path / "direct", 1203, events.append, pace=False)
    try:
        await sim.connect()
        for packet in pick:
            await sim.control(Control.model_validate(packet))
        assert sim.task and sim.status == "running" and sim.color == "red"
        while sim.cycle == 0 and not sim.task.done():
            await asyncio.sleep(0)
        for packet in stop:
            await sim.control(Control.model_validate(packet))
        assert sim.status == "stopped" and sim.camera.frozen and not sim.lease
        assert sim.cycle > 0 and not sim.held_color
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_confirmation_needs_live_authority(tmp_path: Path, rendering):
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        for fresh in (True, False):
            if not fresh:
                await sim.control(Control(action="reset", revision=sim.revision))
            for source in ("button", "voice", "text", "realtime"):
                await sim.control(
                    Control.model_validate(
                        dict(
                            action="resume",
                            revision=sim.revision,
                            plan_id=sim.plan_id,
                            source=source,
                            text="执行",
                        )
                    )
                )
                assert (
                    sim.task is None and not sim.lease and not sim.cycle and not sim.job
                )
                assert any(e["kind"] == "rejected" for e in events[-2:])
        await sim.control(
            Control(
                action="preview",
                goal="place_on",
                object="green",
                support="red",
                revision=sim.revision,
            )
        )
        job = sim.job
        assert job and sim.status == "preview"
        await sim.control(Control(action="verify", revision=sim.revision))
        assert sim.job is job and sim.status == "preview" and not sim.checks
        assert events[-2]["checks"]["criterion"] == "observed_object_on_support"
        assert events[-2]["checks"]["status"] == "failed"
        await sim.control(
            Control.model_validate(
                dict(
                    action="preview",
                    goal="pick",
                    object="red",
                    source="text",
                    text="Preview picking up the red block without executing it",
                    revision=sim.revision,
                    manual_confirmation=True,
                )
            )
        )
        assert sim.manual and sim.color == "red" and sim.status == "preview"
        old = Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
        for source in ("text", "voice", "realtime"):
            await sim.control(old.model_copy(update={"source": source, "text": "run"}))
            assert (
                not sim.cycle and sim.status == "preview" and sim.plan_id == old.plan_id
            )
        await sim.control(old)
        await _wait_for_authorized_motion(sim)
        assert sim.held_color == "red" and sim.status == "passed"
        at = sim.cycle
        await sim.control(
            Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
        )
        assert sim.cycle == at and not sim.lease and not sim.job
    finally:
        await sim.close()


async def _wait_for_authorized_motion(sim: LiveStack) -> None:
    assert sim.task
    await sim.task


@pytest.mark.asyncio
@pytest.mark.timeout(60)
async def test_form_revokes_running_goal_and_requires_fresh_confirmation(
    tmp_path: Path, rendering
):
    node = shutil.which("node")
    if not node:
        pytest.skip("Studio form needs Node.js")
    form = Path(__file__).parents[1] / "cli" / "robo" / "live-form.cjs"
    words = ["撤销当前预览", "取消任务", "Cancel the plan.", "停，改成拿绿块"]
    placement = [
        ("Preview red on green, do not execute.", "red", "green"),
        (
            "Preview putting the red block on the green block without executing it",
            "red",
            "green",
        ),
        ("Preview placing block 2 on top of block 1 without executing", "green", "red"),
    ]
    rows = [{"text": w, "status": "running"} for w in words]
    rows.extend({"text": line} for line, _, _ in placement)
    packets = json.loads(
        subprocess.run(
            [node, str(form)],
            input=json.dumps(rows),
            text=True,
            capture_output=True,
            check=True,
        ).stdout
    )
    events = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        for group in packets[: len(words)]:
            await sim.control(
                Control(
                    action="preview", goal="pick", object="red", revision=sim.revision
                )
            )
            old = Control(action="resume", revision=sim.revision, plan_id=sim.plan_id)
            start = sim.cycle
            await sim.control(old)
            while sim.cycle < start + 6 and sim.task and not sim.task.done():
                await asyncio.sleep(0)
            assert sim.status == "running" and sim.cycle >= start + 6
            running = sim.plan_id
            mark = len(events)
            for payload in group:
                await sim.control(Control.model_validate(payload))
            assert sim.status == "stopped" and not sim.lease and not sim.held_color
            assert any(
                e["kind"] == "stopped" and e["acknowledged"] for e in events[mark:]
            )
            assert not sim.requested_goal and not sim.job and sim.goal == "none"
            frame = next(
                e
                for e in events[mark:]
                if e["kind"] == "frame" and e["status"] == "stopped"
            )
            assert not frame["can_resume"] and sim.plan_id > running
            stopped = sim.cycle
            mark = len(events)
            for retry in [
                old,
                Control(action="resume", revision=sim.revision, plan_id=running),
                Control(action="resume", revision=sim.revision),
                Control(
                    action="resume", revision=sim.revision, source="text", text="继续"
                ),
            ]:
                await sim.control(retry)
                assert not sim.task and not sim.lease and sim.cycle == stopped
            assert not any(e["kind"] == "command" for e in events[mark:])
            await sim.control(Control(action="reset", revision=sim.revision))
        stopped = sim.cycle
        for group, (_, color, support) in zip(
            packets[len(words) :], placement, strict=True
        ):
            assert len(group) == 1
            packet = Control.model_validate({**group[0], "revision": sim.revision})
            assert packet.action == "preview" and packet.goal == "place_on"
            await sim.control(packet)
            assert sim.status == "preview" and (sim.color, sim.support) == (
                color,
                support,
            )
            assert sim.cycle == stopped and not sim.task and not sim.lease
        packet = Control(
            action="preview",
            goal="place_on",
            object="green",
            support="red",
            revision=sim.revision,
        )
        for line in [
            "red on green",
            "placing green on red",
            "putting green on red",
            "Do not preview green on red",
            "Preview not placing green on red",
            "Preview red on green, do not execute.",
        ]:
            assert not authorized_local_command(
                packet.model_copy(update={"text": line})
            )
        assert not authorized_local_command(
            packet.model_copy(
                update={"action": "place_on", "goal": None, "text": placement[-1][0]}
            )
        )
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_hover_inspection_and_redundant_stop_preserve_completed_result(
    tmp_path: Path, rendering
):
    events: list[dict[str, Any]] = []
    sim = LiveStack(tmp_path, 1203, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(action="hover", target="green", revision=sim.revision)
        )
        assert sim.task
        await sim.task
        original = sim.checks.copy()
        assert sim.status == "passed" and original["criterion"] == "hover"
        await sim.control(Control(action="verify", revision=sim.revision))
        assert events[-2]["kind"] == "verified"
        assert events[-2]["checks"]["criterion"] == "hover"
        assert events[-2]["checks"]["status"] == "passed"
        assert sim.checks == original and sim.job is None
        cycle = sim.cycle
        await sim.control(Control(action="stop", revision=sim.revision))
        assert sim.status == "passed" and sim.checks == original
        assert sim.cycle == cycle and not sim.lease and sim.camera.frozen
        assert any(
            e["kind"] == "stopped" and e.get("acknowledged") for e in events[-3:]
        )
        await sim.control(Control(action="verify", revision=sim.revision))
        assert events[-2]["checks"]["criterion"] == "hover"
        await sim.control(Control(action="reset", revision=sim.revision))
        assert sim.inspection_job is None and sim.status == "ready"
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_novice_pause_from_shipped_composer_halts_motion(
    tmp_path: Path, rendering
):
    sim = LiveStack(tmp_path, 1203, lambda event: None, pace=False)
    try:
        await sim.connect()
        await sim.control(Control(action="preview", revision=sim.revision))
        await sim.control(Control(action="resume", revision=sim.revision))
        assert sim.task
        while sim.cycle < 5 and not sim.task.done():
            await asyncio.sleep(0)
        script = Path(__file__).parents[1] / "cli" / "robo" / "live-form.cjs"
        result = subprocess.run(
            ["node", str(script)],
            input=json.dumps([
                {"text": "暂停一下", "status": "running", "revision": sim.revision}
            ]),
            capture_output=True,
            text=True,
            check=True,
        )
        packets = json.loads(result.stdout)[0]
        assert len(packets) == 1 and packets[0]["action"] == "stop"
        await sim.control(Control.model_validate(packets[0]))
        stopped = sim.cycle
        await asyncio.sleep(0.05)
        assert sim.status == "stopped" and sim.cycle == stopped
        assert not sim.lease and sim.requested_goal and sim.interrupted_phase
    finally:
        await sim.close()
