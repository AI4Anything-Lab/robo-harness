from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

from pydantic import ValidationError
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.widgets import Button, Static

from vibe.app_server.events import (
    AppServerEvent,
    HistoryEntryAdded,
    HistoryEntryUpdated,
    SessionSnapshot,
    TurnCompleted,
    TurnStarted,
)
from vibe.app_server.models import (
    BlockedEffectState,
    CancelledEffectState,
    CompletedEffectState,
    FailedEffectState,
    HardwareCleanupResult,
    HardwareCommandReceiptOutput,
    HardwareEffectDetail,
    HardwareEffectOutput,
    HardwareSnapshotOutput,
    HardwareStopReceiptOutput,
    HardwareVerificationOutput,
    PublicEffectEntry,
    PublicMessageEntry,
    PublicReasoningEntry,
    PublicTurn,
    PublicTurnStatus,
    SkippedEffectState,
)


@dataclass
class HardwareProgress:
    """A presentation-only summary derived from public effects, scoped to a turn."""

    effects: dict[str, PublicEffectEntry] = field(default_factory=dict)
    phase: str = "Waiting for device events"
    control: str = "No action receipt yet"
    task: str = "Not independently verified"
    stop: str = "Not confirmed"
    lease: str = "Release not confirmed"
    failure: str = ""
    verification: str = ""
    artifacts: dict[str, str] = field(default_factory=dict)
    device: str = ""

    def update(self, entry: PublicEffectEntry) -> None:
        self.effects[entry.id] = entry
        # Rebuild from canonical entries: duplicate patches never double-count
        # actions, and a completed entry loaded from history works identically.
        rebuilt = HardwareProgress(effects=self.effects)
        for effect in self.effects.values():
            rebuilt._apply(effect)
        self.__dict__.update(rebuilt.__dict__)

    def _apply(self, entry: PublicEffectEntry) -> None:
        if not isinstance(entry.detail, HardwareEffectDetail):
            return
        args = entry.detail.input
        if args and args.device_id:
            if self.device and self.device != args.device_id:
                # Do not combine verification/cleanup from different devices.
                self.task = "Not independently verified"
                self.stop = "Not confirmed"
                self.lease = "Release not confirmed"
                self.control = "No action receipt yet"
            self.device = args.device_id
        state = entry.state
        if args and (
            args.code is not None
            or args.actions
            or args.action in {"move_to", "move_cartesian", "gripper", "home", "arm"}
        ):
            self.task = "Reverification required after motion"
            self.stop = "Not confirmed"
        if isinstance(state, BlockedEffectState):
            self.phase = "Awaiting approval"
        elif isinstance(state, CancelledEffectState | SkippedEffectState):
            self.phase = (
                "Cancelled" if isinstance(state, CancelledEffectState) else "Skipped"
            )
            self.failure = state.reason
        elif isinstance(state, FailedEffectState):
            self.phase = "Tool failed"
            self.failure = f"{entry.detail.display.summary}: {state.error.message}"
            if source := re.search(r"source_uri=(file://[^\s,]+)", state.error.message):
                self.artifacts["source"] = source.group(1)
        elif isinstance(state, CompletedEffectState):
            self.phase = "Model generating next step"
            try:
                output = HardwareEffectOutput.model_validate(state.output)
            except ValidationError:
                self.failure = (
                    "Cannot parse device receipt; inspect the raw tool result"
                )
                return
            self._output(output)
        else:
            self.phase = f"Executing: {entry.detail.display.summary}"
            text = getattr(state, "output_text", "")
            if text:
                self.phase = _live_phase(text.strip().splitlines()[-1])

    def _output(self, output: HardwareEffectOutput) -> None:
        if output.lease:
            self.lease = "Held; release pending"
        if output.released is True:
            self.lease = "Released"
        self._snapshot(output.snapshot)
        for receipt in output.receipts or []:
            self._receipt(receipt)
        if output.receipt:
            self._receipt(output.receipt)
        if policy := output.policy:
            self.artifacts["source"] = policy.source_uri
            for receipt in policy.receipts:
                self._receipt(receipt)
                if receipt.command_id in self.failure:
                    for step in policy.steps:
                        if (
                            isinstance(step.output, dict)
                            and step.output.get("command_id") == receipt.command_id
                        ):
                            self.failure += f" · Policy line {step.line} ({step.name})"
                            break
            self._snapshot(policy.snapshot)
            for step in policy.steps:
                if step.kind == "stop" and isinstance(step.output, dict):
                    self.stop = (
                        "ACK confirmed"
                        if step.output.get("acknowledged") is True
                        else "Not confirmed"
                    )
            if policy.report and policy.task_outcome == "passed":
                self._report(policy.report)
            elif policy.report:
                self._report(policy.report)
                if policy.task_outcome != "passed" and policy.report.status == "passed":
                    self.task = "Verification stale; reverify"
        if output.report:
            self._report(output.report)

    def _snapshot(self, snapshot: HardwareSnapshotOutput | None) -> None:
        if snapshot is None:
            return
        self.device = snapshot.device_id
        uri = snapshot.state.get("recording_uri")
        if isinstance(uri, str):
            self.artifacts["video"] = uri

    def _receipt(
        self, receipt: HardwareCommandReceiptOutput | HardwareStopReceiptOutput
    ) -> None:
        if isinstance(receipt, HardwareStopReceiptOutput):
            self.stop = "ACK confirmed" if receipt.acknowledged else "Not confirmed"
            return
        self.task = "Reverification required after motion"
        self.stop = "Not confirmed"
        motion = receipt.result.get("motion")
        if isinstance(motion, dict):
            reached = motion.get("reached") is True
            status = "Reached" if reached else "Not reached"
            reason = motion.get("reason", "unknown")
            error = motion.get("error_max_m")
            error_text = (
                f"{error * 1000:.1f} mm"
                if isinstance(error, (int, float))
                else "Unknown"
            )
            self.control = f"{status} · {reason} · Error {error_text} · {motion.get('cycles', '?')} cycles"
            if not reached:
                self.failure = f"Move did not reach: {reason}（{receipt.command_id}）"
            uri = motion.get("trace_uri")
            if isinstance(uri, str):
                self.artifacts["trace"] = uri
        else:
            self.control = f"Action receipt {receipt.status} (convergence not reported)"
        if receipt.status != "completed":
            self.failure = (
                receipt.error or f"Action {receipt.status}：{receipt.command_id}"
            )

    def _report(self, report: HardwareVerificationOutput) -> None:
        self.task = f"{report.criterion}：{report.status}"
        checks = "\n".join(
            f"{check.name}: {check.status} · {check.observed}"
            for check in report.checks
        )
        self.verification = f"{report.summary}\n{checks}"
        if report.status != "passed":
            self.failure = f"Independent verification failed: {report.criterion} · {report.summary}"

    def summary(self) -> str:
        return (
            f"Robo · {self.device or 'Device discovery'} · {self.phase}\n"
            f"Control: {self.control}\nTask: {self.task}\n"
            f"Actor cleanup (tool receipts): stop {self.stop} · Lease {self.lease}"
        )


def _live_phase(message: str) -> str:
    # These are presentation labels for the existing text stream, not inferred
    # approach/lift intent or additional device state.
    labels = {
        "device_observed": "Observation updated",
        "command_completed": "Action receipt received; policy continuing",
        "command_failed": "Action failed",
        "command_cancelled": "Action cancelled",
        "task_verification_completed": "Independent verification returned",
        "stop_requested": "Stopping; awaiting ACK",
        "stop_acknowledged": "Stop ACK confirmed",
    }
    for kind, label in labels.items():
        if kind in message:
            return label
    if "command_started" in message:
        action = message.rsplit(" · ", 1)[-1]
        label = {
            "move_to": "Move to target",
            "move_cartesian": "Incremental move",
            "gripper_close": "Close gripper (grasp not verified)",
            "gripper_open": "Open gripper",
            "home": "Home",
        }.get(action, action)
        return f"Executing: {label} ({action})"
    return f"Executing: {message}"


def local_artifact_path(uri: str) -> Path | None:
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc not in {"", "localhost"}:
        return None
    path = Path(unquote(parsed.path))
    if not path.is_absolute() or path.suffix.lower() not in {
        ".mp4",
        ".py",
        ".json",
        ".jsonl",
    }:
        return None
    return path


class HardwareProgressPanel(Vertical):
    """Fixed above the input; does not disappear when tool groups collapse."""

    DEFAULT_CSS = """
    HardwareProgressPanel { height: auto; max-height: 13; border-top: solid $primary; padding: 0 1; }
    HardwareProgressPanel .hardware-summary { height: auto; max-height: 6; }
    HardwareProgressPanel .hardware-details { height: auto; max-height: 5; overflow-y: auto; }
    HardwareProgressPanel Horizontal { height: 1; }
    HardwareProgressPanel Button { height: 1; min-width: 12; border: none; margin-right: 1; padding: 0 1; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.progress = HardwareProgress()
        self.turn_id: str | None = None
        self.turn_error = ""
        self.cleanup: HardwareCleanupResult | None = None
        self.display = False

    def compose(self) -> ComposeResult:
        yield Static("", classes="hardware-summary", markup=False)
        with Horizontal():
            yield Button("Result / failure", id="hardware-details", compact=True)
            yield Button("Open video", id="hardware-video", disabled=True, compact=True)
            yield Button(
                "Policy source", id="hardware-source", disabled=True, compact=True
            )
            yield Button(
                "Motion trace", id="hardware-trace", disabled=True, compact=True
            )
        yield Static("", classes="hardware-details", markup=False)

    def reset(self, turn_id: str | None = None) -> None:
        self.progress = HardwareProgress()
        self.turn_id = turn_id
        self.turn_error = ""
        self.cleanup = None
        self.display = False
        if self.is_mounted:
            self.query_one(".hardware-details", Static).display = False

    def handle_event(self, event: AppServerEvent) -> None:
        if isinstance(event, TurnStarted):
            self.reset(event.turn.id)
        elif isinstance(event, SessionSnapshot):
            self.reset(event.state.latest_turn.id if event.state.latest_turn else None)
            for entry in event.state.history or []:
                if (
                    isinstance(entry, PublicEffectEntry)
                    and entry.turn_id == self.turn_id
                ):
                    self._entry(entry)
            if event.state.latest_turn:
                self._finish(event.state.latest_turn)
        elif isinstance(event, HistoryEntryAdded | HistoryEntryUpdated):
            if isinstance(event.entry, PublicEffectEntry):
                self._entry(event.entry)
            elif isinstance(event.entry, PublicReasoningEntry) or (
                isinstance(event.entry, PublicMessageEntry)
                and event.entry.role == "assistant"
            ):
                if not any(
                    effect.state.status in {"running", "pending", "blocked"}
                    for effect in self.progress.effects.values()
                ):
                    self.progress.phase = "Model generating next step"
        elif isinstance(event, TurnCompleted) and event.turn.id == self.turn_id:
            self._finish(event.turn)
        self._refresh_summary()

    def _entry(self, entry: PublicEffectEntry) -> None:
        if not isinstance(entry.detail, HardwareEffectDetail):
            return
        if self.turn_id != entry.turn_id:
            self.reset(entry.turn_id)
        self.progress.update(entry)
        self.display = True

    def _finish(self, turn: PublicTurn) -> None:
        status = turn.status
        self.turn_error = turn.error.message if turn.error else ""
        self.cleanup = turn.hardware_cleanup
        if self.cleanup and (self.cleanup.devices or self.cleanup.error):
            self.display = True
        if status is not PublicTurnStatus.IN_PROGRESS:
            self.progress.phase = {
                PublicTurnStatus.COMPLETED: "Turn ended (see results below)",
                PublicTurnStatus.INTERRUPTED: "Turn interrupted",
                PublicTurnStatus.FAILED: "Turn failed",
            }.get(status, str(status))

    def _cleanup_text(self) -> tuple[str, str]:
        if self.cleanup is None:
            return "", ""
        lines: list[str] = []
        reports: list[str] = []
        for device in self.cleanup.devices:
            stop = (
                "ACK confirmed"
                if device.stop and device.stop.acknowledged
                else "ACK not confirmed"
            )
            release = {
                "released": "Released",
                "no_lease": "No lease to release",
                "unconfirmed": "Release not confirmed",
            }[device.release]
            lines.append(
                f"Fallback · {device.device_id}: Stop {stop} · Lease {release}"
            )
            if report := device.verification:
                reports.append(
                    f"Fallback verification · {device.device_id}：{report.criterion}：{report.status}\n"
                    f"{report.summary}\n"
                    + "\n".join(
                        f"{check.name}: {check.status} · {check.observed}"
                        for check in report.checks
                    )
                )
            reports.extend(
                f"Fallback failure · {device.device_id} · {operation}：{error}"
                for operation, error in device.errors.items()
            )
        if self.cleanup.error:
            reports.append(f"Fallback incomplete: {self.cleanup.error}")
        summary = (
            lines[0]
            if len(lines) == 1
            else (f"Fallback: {len(lines)} devices; see details" if lines else "")
        )
        if self.cleanup.error:
            summary = "Fallback incomplete; see details"
        return summary, "\n".join([*lines, *reports])

    def _refresh_summary(self) -> None:
        if not self.is_mounted:
            return
        cleanup_summary, cleanup_detail = self._cleanup_text()
        summary = self.progress.summary()
        if cleanup_summary:
            summary += f"\n{cleanup_summary}"
        self.query_one(".hardware-summary", Static).update(Content(summary))
        failures = []
        if self.turn_error:
            failures.append(f"Turn error: {self.turn_error}")
        if self.progress.failure:
            failures.append(f"Tool failure: {self.progress.failure}")
        detail = "\n".join(failures or ["No recorded failures"])
        detail += f"\nActor verification: {self.progress.verification or 'No independent verification report'}"
        if cleanup_detail:
            detail += f"\n{cleanup_detail}"
        self.query_one(".hardware-details", Static).update(Content(detail))
        for name in ("video", "source", "trace"):
            uri = self.progress.artifacts.get(name, "")
            self.query_one(f"#hardware-{name}", Button).disabled = (
                local_artifact_path(uri) is None
            )

    def on_mount(self) -> None:
        self.query_one(".hardware-details", Static).display = False
        self._refresh_summary()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        name = (event.button.id or "").removeprefix("hardware-")
        if name == "details":
            details = self.query_one(".hardware-details", Static)
            details.display = not details.display
            return
        if uri := self.progress.artifacts.get(name):
            self.run_worker(self._open_artifact(uri), exclusive=True)

    async def _open_artifact(self, uri: str) -> None:
        path = local_artifact_path(uri)
        if path is None or not await asyncio.to_thread(path.is_file):
            self.notify(
                "File is not ready or is not local. The recording may still be writing.",
                severity="warning",
            )
            return
        if sys.platform == "darwin":
            arguments = (
                ["open", str(path)]
                if path.suffix.lower() == ".mp4"
                else ["open", "-t", str(path)]
            )
        else:
            arguments = [
                "xdg-open",
                str(path if path.suffix.lower() == ".mp4" else path.parent),
            ]
        try:
            process = await asyncio.create_subprocess_exec(
                *arguments,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()
            if process.returncode:
                self.notify(f"Cannot open: {path}", severity="warning")
        except OSError:
            self.notify(f"Cannot open: {path}", severity="warning")
