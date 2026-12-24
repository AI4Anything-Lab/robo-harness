from __future__ import annotations

import asyncio
from pathlib import Path
import platform
import sys
from typing import Any

from pydantic import ValidationError
import pytest

from vibe.hardware_sim._live_plan import Control
from vibe.hardware_sim._live_sort import LiveSort
from vibe.hardware_sim.live import LiveStack

# OSMesa on a shared Linux runner can take over 40 s per 512px RGB-D item.
# Only an independently verified placement earns another interval.
_ITEM_SECONDS = 60


@pytest.fixture
def rendering(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    pytest.importorskip("robosuite")


def test_order_requires_a_permutation():
    for order in [["bread"], ["can", "can", "milk", "cereal"], ["a", "b", "c", "d"]]:
        with pytest.raises(ValidationError):
            Control.model_validate({"revision": 1, "action": "propose", "order": order})


def change(sim: LiveSort, action: str, **kwargs: Any) -> Control:
    return Control.model_validate({
        "action": action,
        "revision": sim.revision,
        "frame": sim.frame,
        "phase_id": sim.phase_id,
        "plan_id": sim.plan_id,
        "proposal_id": sim.proposal_id,
        **kwargs,
    })


@pytest.mark.asyncio
@pytest.mark.timeout(2 * _ITEM_SECONDS)
async def test_contact_lock_approval_and_local_stop(tmp_path: Path, rendering):
    events: list[dict[str, Any]] = []
    sim = LiveSort(tmp_path, 2702, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(change(sim, "resume", source="model"))
        assert sim.task is None
        await sim.control(change(sim, "resume"))
        assert sim.task
        while not sim.contact and not sim.task.done():
            await asyncio.sleep(0)
        assert sim.contact
        order = ["can", "bread", "milk", "cereal"]
        await sim.control(
            change(sim, "propose", order=order, phase_id=sim.phase_id - 1)
        )
        assert not sim.proposal
        await sim.control(
            change(sim, "propose", order=["milk", "can", "bread", "cereal"])
        )
        assert not sim.proposal
        await sim.control(change(sim, "propose", order=order, source="model"))
        assert sim.proposal == order and sim.order != order
        await sim.control(change(sim, "approve", source="model"))
        assert not sim.approved
        await sim.control(change(sim, "approve"))
        assert sim.approved and sim.order != order
        while not sim.done and not sim.task.done():
            await asyncio.sleep(0)
        assert sim.done == ["can"] and sim.order == order and sim.current == "bread"
        assert [
            e["kind"] for e in events if e["kind"] in {"queued", "applied", "settled"}
        ] == ["queued", "settled", "applied"]
        while not sim.contact and not sim.task.done():
            await asyncio.sleep(0)
        assert sim.contact
        await sim.control(
            change(sim, "propose", order=["can", "bread", "cereal", "milk"])
        )
        late = change(sim, "approve")
        await sim.control(Control(action="stop", revision=0))
        assert not sim.lease and not sim.proposal and sim.status == "stopped"
        await sim.control(late)
        await sim.control(change(sim, "resume"))
        assert sim.task is None and sim.order == order
    finally:
        await sim.close()


@pytest.mark.asyncio
async def test_preview_requires_explicit_confirmation(tmp_path: Path, rendering):
    sim = LiveStack(tmp_path, 1203, lambda e: None, pace=False)
    try:
        await sim.connect()
        await sim.control(
            Control(
                action="preview",
                source="model",
                revision=0,
                frame=sim.frame,
                goal="stack",
            )
        )
        assert sim.manual
        await sim.control(
            Control(action="resume", source="voice", revision=sim.revision)
        )
        assert not sim.task and not sim.lease
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(4 * _ITEM_SECONDS + 30)  # Four items plus setup and cleanup
@pytest.mark.parametrize(
    "reply", ["before", "after", "in_transit", "cancel", "discard", "stop"]
)
async def test_review_at_verified_boundary(tmp_path: Path, rendering, reply: str):
    events: list[dict[str, Any]] = []
    progress: asyncio.Timeout | None = None

    def record(event: dict[str, Any]) -> None:
        events.append(event)
        if event["kind"] == "settled" and progress is not None:
            progress.reschedule(asyncio.get_running_loop().time() + _ITEM_SECONDS)

    sim = LiveSort(tmp_path, 2702, record, pace=False)
    order = ["can", "bread", "milk", "cereal"]
    try:
        await sim.connect()
        await sim.control(change(sim, "resume"))
        task = sim.task
        assert task
        review = {"source": "system", "review_id": "astra-1"}
        await sim.control(change(sim, "review", **review))
        request = change(
            sim, "propose", order=order, source="model", review_id="astra-1"
        )
        if reply in {"before", "discard", "stop"}:
            await sim.control(request)
        await asyncio.wait_for(task, timeout=_ITEM_SECONDS)
        assert sim.done == ["can"] and sim.status == "stopped"
        assert not sim.lease and sim.camera.frozen and not sim.contact
        assert sum(e["kind"] == "command" for e in events) == 9
        assert any(e["kind"] == "review_paused" for e in events)
        await sim.control(change(sim, "resume"))
        assert sim.task is task
        if reply == "cancel":
            await sim.control(change(sim, "cancel_review", **review))
            await sim.control(request)
            assert not sim.review_id and not sim.proposal
            return
        if reply == "stop":
            late = change(sim, "approve")
            await sim.control(change(sim, "stop"))
            await sim.control(late)
            assert not sim.proposal and sim.order != order
            return
        if reply in {"after", "in_transit"}:
            await sim.control(request.model_copy(update={"review_id": "wrong"}))
            assert not sim.proposal
            if reply == "after":
                request = request.model_copy(update={"revision": sim.revision})
            await sim.control(request)
        assert sim.proposal == order and sim.order != order
        await sim.control(change(sim, "approve", source="model"))
        assert sim.order != order
        if reply == "discard":
            await sim.control(change(sim, "discard"))
            assert sim.order != order and not sim.proposal
        else:
            await sim.control(change(sim, "approve"))
            assert sim.order == order and sim.status == "preview"
        assert not sim.lease and sim.task is task
        if reply in {"before", "discard"}:
            await sim.control(change(sim, "resume"))
            assert sim.task and sim.task is not task
            async with asyncio.timeout(_ITEM_SECONDS) as progress:
                await sim.task
            assert sim.status == "passed" and sim.done == sim.order
            assert [e["item"] for e in events if e["kind"] == "settled"] == sim.order
            assert sum(e["kind"] == "receipt" for e in events) == 36
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_pause_before_contact_can_reobserve_and_resume(tmp_path: Path, rendering):
    events: list[dict[str, Any]] = []
    sim = LiveSort(tmp_path, 2702, events.append, pace=False)
    try:
        await sim.connect()
        await sim.control(change(sim, "resume"))
        assert sim.task
        while sim.cycle < 2 and not sim.task.done():
            await asyncio.sleep(0)
        job = sim.job
        await sim.control(change(sim, "stop"))
        assert sim.status == "stopped" and not sim.contact and not sim.lease
        assert not events[-1]["locked"]
        await sim.control(change(sim, "resume"))
        assert sim.status == "running" and sim.task and sim.job is not job
        assert not sim.done and sim.current == "can"
    finally:
        await sim.close()


@pytest.mark.asyncio
@pytest.mark.timeout(90)
async def test_local_sort_clauses_reach_backend_as_unexecuted_proposals(
    tmp_path: Path, rendering
):
    import json
    import subprocess

    sim = LiveSort(tmp_path, 2702, lambda event: None, pace=False)
    examples = [
        ("下一件不要麦片", None),
        ("下一件不是面包，是牛奶", None),
        ("麦片最后，牛奶下一件", ["milk", "can", "bread", "cereal"]),
        ("下一件牛奶，麦片最后", ["milk", "can", "bread", "cereal"]),
        ("Can you put milk next?", ["milk", "can", "bread", "cereal"]),
        ("Can you put the can last?", ["milk", "bread", "cereal", "can"]),
    ]
    try:
        await sim.connect()
        original = sim.order.copy()
        script = Path(__file__).parents[1] / "cli" / "robo" / "live-form.cjs"
        for text, expected in examples:
            state = dict(
                goal="sort",
                manual=True,
                done=sim.done,
                order=sim.order,
                plan_id=sim.plan_id,
                phase_id=sim.phase_id,
                proposal_id=sim.proposal_id,
            )
            result = subprocess.run(
                ["node", str(script)],
                text=True,
                capture_output=True,
                check=True,
                input=json.dumps([
                    dict(
                        text=text,
                        status=sim.status,
                        frame=sim.frame,
                        revision=sim.revision,
                        state=state,
                    )
                ]),
            )
            packets = json.loads(result.stdout)[0]
            assert all(packet["action"] in {"note", "propose"} for packet in packets)
            for packet in packets:
                await sim.control(Control.model_validate(packet))
            assert sim.proposal == expected
            assert (
                sim.order == original
                and not sim.task
                and not sim.lease
                and sim.cycle == 0
            )
            if sim.proposal:
                await sim.control(change(sim, "discard"))
            assert sim.proposal is None
    finally:
        await sim.close()
