from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
import sys
from typing import ClassVar
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Select, Static

from vibe.app_server.models import HardwareDeviceOutput
from vibe.app_server.protocol import HardwareSetupCancelResponse, HardwareSetupResponse


def robot_label(device: HardwareDeviceOutput) -> str:
    physical = device.metadata.get("is_physical")
    kind = (
        "Physical device"
        if physical is True
        else (
            "Simulator"
            if physical is False or device.transport == "simulator"
            else "Device type unspecified"
        )
    )
    return f"{device.model} · {device.device_id} · {kind}"


class RobotScreen(ModalScreen[None]):
    """Idle-only operator setup via public server APIs; never executes policies."""

    BINDINGS: ClassVar = [Binding("escape", "close", "Close")]
    DEFAULT_CSS = """
    RobotScreen { align: center middle; background: $background 85%; }
    RobotScreen ToastRack { dock: top; align: right top; margin: 0; }
    #robot-content { width: 92%; max-width: 110; height: auto; max-height: 90%; border: solid $primary; padding: 1 2; }
    #robot-content Static { height: auto; margin-bottom: 1; }
    #robot-content Select { margin-bottom: 1; }
    #robot-content Horizontal { height: auto; }
    #robot-content Button { width: 1fr; min-width: 0; margin-right: 1; padding: 0 1; }
    #robot-close { margin-right: 0; }
    """

    def __init__(
        self,
        setup: Callable[..., Awaitable[HardwareSetupResponse]],
        *,
        cancel: Callable[[str], Awaitable[HardwareSetupCancelResponse]] | None = None,
    ) -> None:
        super().__init__(id="robot-setup")
        self._setup = setup
        self._cancel = cancel
        self._operation_id: str | None = None
        self._load_task: asyncio.Task[object] | None = None
        self._close_requested = False
        self._response = HardwareSetupResponse()
        self._busy = False
        self._image_uri: str | None = None

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="robot-content"):
            yield Static(
                "Choose robot → Connect → Inspect capabilities and observation",
                markup=False,
            )
            yield Static(
                "Checking model configuration and robot connection…",
                id="robot-status",
                markup=False,
            )
            yield Select([], prompt="Choose robot", id="robot-device")
            yield Static("", id="robot-capabilities", markup=False)
            yield Static("No observation yet.", id="robot-observation", markup=False)
            with Horizontal(id="robot-actions"):
                yield Button("Refresh", id="robot-refresh")
                yield Button(
                    "Connect and read",
                    id="robot-connect",
                    variant="primary",
                    disabled=True,
                )
                yield Button("Open image", id="robot-image", disabled=True)
                yield Button("Back to task", id="robot-close")
            yield Static(
                "Connecting does not acquire a lease, arm, or move the robot. This selection applies to subsequent tasks.",
                markup=False,
            )

    def on_resize(self, event: events.Resize) -> None:
        self.call_after_refresh(self._reveal_focused_control)

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        self.call_after_refresh(self._reveal_focused_control)

    def _reveal_focused_control(self) -> None:
        if not self.is_mounted or self.focused is None:
            return
        # Resize and wrapped labels change geometry after focus is assigned.
        # Reveal the whole action row, including buttons of different heights.
        target = (
            self.query_one("#robot-actions", Horizontal)
            if isinstance(self.focused, Button)
            else self.focused
        )
        self.scroll_to_widget(target, animate=False, immediate=True)

    async def on_mount(self) -> None:
        self.query_one("#robot-content").border_title = "Robo · Robot"
        self.run_worker(self._load())

    async def _load(self, *, connect: bool = False) -> None:
        if self._busy:
            return
        self._load_task = asyncio.current_task()
        self._operation_id = uuid4().hex
        selected = self.query_one("#robot-device", Select).value
        device_id = selected if isinstance(selected, str) else None
        self._busy = True
        for button in self.query(Button):
            button.disabled = button.id != "robot-close"
        self.query_one("#robot-close", Button).label = "Cancel and return"
        self.query_one(Select).disabled = True
        self.query_one("#robot-status", Static).update(
            "Connecting and reading observation…"
            if connect
            else "Checking model configuration and discovering robots…"
        )
        try:
            self._response = await self._setup(
                device_id,
                connect=connect,
                **({"operation_id": self._operation_id} if self._cancel else {}),
            )
            picker = self.query_one("#robot-device", Select)
            picker.set_options([
                (robot_label(d), d.device_id) for d in self._response.devices
            ])
            ids = {d.device_id for d in self._response.devices}
            choice = device_id or self._response.selected_device_id
            if choice in ids:
                picker.value = choice
            model_status = (
                "Configured; API connectivity not tested"
                if self._response.model_configured
                else "Configuration needs attention"
            )
            status = (
                f"Model: {self._response.model_name or 'Not selected'} · {model_status}"
            )
            if self._response.selected_device_id:
                label = (
                    "Current task robot"
                    if self._response.selection_confirmed
                    else "Previous selection (not confirmed this time)"
                )
                status += f"\n{label}：{self._response.selected_device_id}"
            if not ids:
                status += "\nNo robots found. Check device connections in /mcp."
            if self._response.issues:
                status += "\n" + "\n".join(self._response.issues)
            self.query_one("#robot-status", Static).update(status)
            self._show_observation()
        except Exception as exc:
            self._response = HardwareSetupResponse()
            self.query_one("#robot-status", Static).update(
                f"Robot setup unavailable（{type(exc).__name__}）。Check the connection or start with --legacy-harness."
            )
            self._show_observation()
        finally:
            self._busy = False
            if self.is_mounted and self.query("#robot-close"):
                self.query_one("#robot-close", Button).label = "Back to task"
                self.query_one(Select).disabled = False
                self.query_one("#robot-refresh", Button).disabled = False
                self.query_one("#robot-close", Button).disabled = False
                self._show_capabilities()
                self._show_observation()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "robot-device":
            self._show_capabilities()
            self._show_observation()

    def _show_capabilities(self) -> None:
        selected = self.query_one(Select).value
        device = next(
            (d for d in self._response.devices if d.device_id == selected), None
        )
        self.query_one("#robot-connect", Button).disabled = self._busy or device is None
        if device is None:
            self.query_one("#robot-capabilities", Static).update(
                "Choose a device to inspect its declared capabilities."
            )
            return
        env = device.metadata.get(
            "environment", "Unspecified; inspect the current observation"
        )
        viewer = device.metadata.get("has_viewer")
        recording = device.metadata.get("records_video")
        state = lambda value: (
            "Enabled in configuration"
            if value is True
            else ("Disabled" if value is False else "Unspecified")
        )
        text = (
            f"{robot_label(device)}\nEnvironment: {env}\n"
            f"Actions: {', '.join(a.name for a in device.actions) or 'None'}\n"
            f"Independent verification: {', '.join(v.name for v in device.verifications) or 'Unspecified'}\n"
            f"Viewer：{state(viewer)} · Recording: {state(recording)}"
        )
        self.query_one("#robot-capabilities", Static).update(text)

    def _show_observation(self) -> None:
        snapshot = self._response.snapshot
        self._image_uri = None
        text = "No observation for the selected robot yet."
        if snapshot and snapshot.device_id == self.query_one(Select).value:
            text = f"Latest observation: {snapshot.observed_at or 'Time unspecified'} · Sequence {snapshot.sequence}\nDevice status: {snapshot.status}"
            position = snapshot.state.get("end_effector_position")
            if isinstance(position, list):
                text += f"\nEnd-effector position (proprioception): {position}"
            for evidence in snapshot.evidence:
                if evidence.modality == "rgb" and self._local_image(evidence.uri):
                    self._image_uri = evidence.uri
                    break
            if self._image_uri is None:
                text += "\nThe device has no locally available RGB image."
        self.query_one("#robot-observation", Static).update(text)
        self.query_one("#robot-image", Button).disabled = (
            self._busy or self._image_uri is None
        )

    @staticmethod
    def _local_image(uri: str) -> Path | None:
        parsed = urlsplit(uri)
        path = Path(unquote(parsed.path))
        if (
            parsed.scheme == "file"
            and parsed.netloc in {"", "localhost"}
            and path.is_absolute()
            and path.suffix.lower() in {".png", ".jpg", ".jpeg"}
        ):
            return path
        return None

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "robot-refresh":
            self.run_worker(self._load())
        elif event.button.id == "robot-connect":
            self.run_worker(self._load(connect=True))
        elif event.button.id == "robot-close":
            self.action_close()
        elif event.button.id == "robot-image" and self._image_uri:
            path = self._local_image(self._image_uri)
            if path is None or not await asyncio.to_thread(path.is_file):
                self.notify(
                    "The image is missing or is not stored locally.", severity="warning"
                )
                return
            try:
                process = await asyncio.create_subprocess_exec(
                    "open" if sys.platform == "darwin" else "xdg-open",
                    str(path),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await process.wait()
                if process.returncode:
                    self.notify("Cannot open the current image.", severity="warning")
            except OSError:
                self.notify("Cannot open the current image.", severity="warning")

    def action_close(self) -> None:
        if self._close_requested:
            return
        self._close_requested = True
        if not self._busy:
            self.dismiss(None)
            return
        self.run_worker(self._cancel_and_close())

    async def _cancel_and_close(self) -> None:
        try:
            self.query_one("#robot-status", Static).update(
                "Cancelling; waiting for the connection check to finish…"
            )
            task = self._load_task
            if self._cancel and self._operation_id:
                async with asyncio.timeout(6):
                    result = await self._cancel(self._operation_id)
                if not result.settled and task is not None and not task.done():
                    raise RuntimeError("Cancellation not acknowledged")
            if task is not None and not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            self.dismiss(None)
        except asyncio.CancelledError:
            self._close_requested = False
            raise
        except Exception as exc:
            self.query_one("#robot-status", Static).update(
                f"Cancellation not confirmed（{type(exc).__name__}），Retry; cancellation is only confirmed after the background check ends."
            )
            self._close_requested = False
