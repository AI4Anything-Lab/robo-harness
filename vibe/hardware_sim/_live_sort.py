"""One verified item per planning phase, with operator-approved suffix edits."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vibe.hardware_sim._live_plan import DEFAULT_ORDER, Control, Item, Plan
from vibe.hardware_sim._pickplace_all import goals
from vibe.hardware_sim._sort_plan import sort_plan
from vibe.hardware_sim.live import PANDA, LiveStack


def confirmed_prefix(report: dict[str, Any], prefix: list[Item]) -> bool:
    checks = {c["name"]: c for c in report["checks"]}
    observed = checks["placement_order"]["observed"]
    cycles = observed["first_stable_cycles"]
    return (
        observed["objects"] == prefix
        and all(
            checks[f"{item}_released_and_settled"]["status"] == "passed"
            for item in prefix
        )
        and all(
            cycles[a] < cycles[b] for a, b in zip(prefix[:-1], prefix[1:], strict=True)
        )
    )


class LiveSort(LiveStack):
    scene = "PickPlaceAll"
    default_goal = "sort"

    def __init__(
        self,
        root: Path,
        seed: int,
        publish: Callable[[dict[str, Any]], None],
        *,
        pace: bool = True,
        order: list[Item] | None = None,
    ) -> None:
        super().__init__(root, seed, publish, pace=pace)
        self.order = list(DEFAULT_ORDER if order is None else order)
        if len(self.order) != len(DEFAULT_ORDER) or set(self.order) != set(
            DEFAULT_ORDER
        ):
            raise ValueError("Invalid sorting order")
        self.done: list[Item] = []
        self.proposal: list[Item] | None = None
        self.approved = False
        self.proposal_id = 0
        self.first_frame = 0
        self.review_id: str | None = None

    @property
    def current(self) -> Item | None:
        return self.order[len(self.done)] if len(self.done) < len(self.order) else None

    def event(self, kind: str, text: str = "", **extra: Any) -> None:
        super().event(kind, text, item=self.current, **extra)

    def show(self) -> None:
        bins = goals()["destinations"]
        overlay = {
            "hand": self.view.project(self.view.hand),
            "table": [],
            "bins": {
                name: self.view.project((v["center_xy"][0], v["center_xy"][1], 0.82))
                for name, v in bins.items()
            },
            "pick": self.view.project(self.job.pick)
            if self.job and self.phase in {"idle", "open", "approach", "descend"}
            else None,
        }
        self.event(
            "frame",
            image=self.image,
            overlay=overlay,
            targets={},
            hand=self.view.hand,
            step=self.step_index,
            seed=self.seed,
            path=self.job.path(self.view) if self.job else [],
            checks=self.checks,
            goal=self.goal,
            locked=self.blocked or self.contact or not self.current,
            order=self.order.copy(),
            done=self.done.copy(),
            proposal=self.proposal,
            approved=self.approved,
            proposal_id=self.proposal_id,
            review_id=self.review_id,
            manual=True,
        )

    def _clear(self) -> None:
        self.review_id = None
        self.proposal = None
        self.approved = False
        self.proposal_id += 1

    async def _halt(self, reason: str) -> bool:
        if self.proposal:
            self.event("expired", "Stopped before boundary")
        self._clear()
        return await super()._halt(reason)

    def _measure(self, item: Item) -> Plan:
        return sort_plan(item, self.camera.locate(item))

    def _current_revision(self, cmd: Control) -> bool:
        # A response may already be in transit when the review stop increments
        # the revision. Only this one outstanding request can cross that stop.
        return super()._current_revision(cmd) or (
            self.status == "stopped"
            and self.review_id is not None
            and cmd.review_id == self.review_id
            and cmd.revision + 1 == self.revision
            and cmd.action in {"propose", "cancel_review"}
        )

    def _review(self, cmd: Control) -> None:
        if cmd.source != "system" or not cmd.review_id:
            raise ValueError("Missing review request")
        if cmd.action == "cancel_review":
            if self.review_id != cmd.review_id:
                raise ValueError("Expired review")
            self.review_id = None
            return
        # At least two packages after the active one must be editable.
        editable = self.order[len(self.done) + 1 :]
        if (
            self.status != "running"
            or self.proposal
            or self.review_id
            or len(editable) <= 1
        ):
            raise ValueError("No editable order to review")
        if cmd.frame is None or not self.first_frame <= cmd.frame <= self.frame:
            raise ValueError("Expired frame")
        self.review_id = cmd.review_id

    def _change(self, cmd: Control) -> None:
        running = self.status == "running"
        if (cmd.plan_id, cmd.phase_id, cmd.proposal_id) != (
            self.plan_id,
            self.phase_id,
            self.proposal_id,
        ):
            raise ValueError("Expired proposal")
        if cmd.action in {"review", "cancel_review"}:
            self._review(cmd)
        elif cmd.action == "propose":
            if cmd.review_id != self.review_id or (
                self.review_id and cmd.source != "model"
            ):
                raise ValueError("Expired review")
            earliest = self.first_frame if running or self.review_id else self.frame
            if cmd.frame is None or not earliest <= cmd.frame <= self.frame:
                raise ValueError("Expired frame")
            n = len(self.done) + int(running)
            if n >= len(self.order) or not cmd.order or cmd.order[:n] != self.order[:n]:
                raise ValueError("Keep completed and active items in place")
            if self.proposal:
                raise ValueError("Confirm or discard the pending proposal first")
            self.review_id = None
            self.proposal = cmd.order.copy()
            self.proposal_id += 1
            self.event(
                "proposed",
                " → ".join(self.proposal),
                request_frame=cmd.frame,
                source=cmd.source,
            )
        elif cmd.source != "button" or not self.proposal:
            raise ValueError("Review the proposal first")
        elif cmd.action == "discard":
            self._clear()
            self.event("discarded", "Proposal discarded")
        elif running:
            if self.approved:
                raise ValueError("Already approved")
            self.approved = True
            self.event("queued", " → ".join(self.proposal))
        else:
            job = self._measure(self.proposal[len(self.done)])
            self.order = self.proposal
            self._clear()
            self._start(job, preview=True)
        self.show()

    async def _apply(self, cmd: Control) -> None:
        if cmd.action == "stop":
            await self._interrupt("Operator stop")
            return
        if self.blocked:
            raise ValueError("Unconfirmed stop")
        if cmd.action == "reset" and self.status != "running":
            self._clear()
            self.done.clear()
            self.phase_id = 0
            await self._reset()
            return
        if cmd.action == "verify" and self.status != "running":
            await self._verify("sort")
            self.show()
            return
        if not self.current or (self.contact and self.status != "running"):
            raise ValueError("Reset before the next run")
        if cmd.action in {"propose", "approve", "discard", "review", "cancel_review"}:
            self._change(cmd)
            return
        if cmd.order is not None or cmd.goal or cmd.target:
            raise ValueError("Use a sorting proposal")
        if (
            self.status == "running"
            or self.proposal
            or self.review_id
            or cmd.action not in {"preview", "resume"}
            or cmd.source != "button"
        ):
            raise ValueError("Review the order and use Run. Press Stop to interrupt.")
        self._start(self._measure(self.current), preview=cmd.action == "preview")
        self.show()

    def _start(self, job: Plan, *, preview: bool) -> None:
        self.revision += 1
        self.plan_id += 1
        # A sorting phase is one independently graded item. Waypoints may
        # advance during inference without invalidating an untouched suffix.
        self.phase_id = len(self.done) + 1
        self.first_frame = self.frame
        self.job = job
        self.step_index = 0
        self.fault = ""
        self.checks = {}
        if preview:
            self.status = "preview"
            self.event("preview", " → ".join(self.order), order=self.order)
        else:
            self.camera.frozen = False
            self.status = "running"
            self.task = asyncio.create_task(self._run(self.revision, job))

    async def _grade(self) -> dict[str, Any]:
        report = await self.runtime.verify(
            PANDA,
            criterion="sort_objects",
            parameters={"order": list(self.order)},
            run_id="live",
        )
        return report.model_dump(mode="json")

    async def _verify(self, goal: str) -> None:
        self.checks = await self._grade()
        self.event("verified", self.checks["status"], checks=self.checks)

    async def _perform(self, rev: int, job: Plan) -> None:
        while self.current:
            item = self.current
            self.event("measured", item, position=job.pick, order=self.order)
            for index, step in enumerate(job.steps):
                if rev != self.revision:
                    return
                self.step_index = index
                await self._execute(step)
            if rev != self.revision:
                return
            report = await self._grade()
            if rev != self.revision:
                return
            if not confirmed_prefix(report, [*self.done, item]):
                self.checks = report
                raise ValueError(
                    f"{item} did not pass the independent bin, stability and order checks"
                )
            self.event("settled", item, checks=report)
            self.done.append(item)
            self.contact = False
            if self.proposal and self.approved:
                self.order = self.proposal
                self.event("applied", " → ".join(self.order), order=self.order)
            elif self.current and (self.proposal or self.review_id):
                await self._pause_for_review(rev, item)
                return
            self._clear()
            self.phase_id += 1
            self.first_frame = self.frame + 1
            self.phase = "idle"
            self.job = None
            self.step_index = 0
            self.capture()
            if not self.current:
                return
            job = self._measure(self.current)
            self.job = job
            self.show()

    async def _pause_for_review(self, rev: int, item: Item) -> None:
        # Release the arm after retreat and grading. Preserve only the
        # suffix draft / request for this exact verified prefix.
        async with self.lock:
            if rev != self.revision:
                return
            if not await super()._halt("Order review"):
                self._clear()
                return
            self.job = None
            self.step_index = 0
            self.phase = "idle"
            self.event("review_paused", item)
            self.capture()
