from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path
import platform
import sys
from typing import Any

from pydantic import ValidationError
import pytest

from vibe.hardware_sim._live_plan import Control, plan, tracking_error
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
        assert sim.checks["status"] == "failed"
        await sim.control(Control(action="reset", revision=sim.revision))
        capture = sim.camera.capture

        def hidden():
            seen, image = capture()
            return replace(seen, red=None, hand=(0, 0, 1.2)), image

        monkeypatch.setattr(sim.camera, "capture", hidden)
        await sim.control(Control(action="stack", revision=sim.revision))
        assert sim.task
        await sim.task
        assert sim.status == "failed" and "Lost sight" in sim.fault and not sim.lease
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
        await sim.control(Control(action="resume", revision=0))
        while sim.cycle == 0 and sim.task and not sim.task.done():
            await asyncio.sleep(0.005)
        assert sim.cycle > 0
        await sim.control(Control(action="stop", revision=0))
        assert sim.status == "stopped" and not sim.lease
        assert signatures() == ready
    finally:
        await sim.close()
