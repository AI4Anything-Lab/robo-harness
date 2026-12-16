from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
import traceback
from typing import Any
import uuid

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from vibe.app_server.events import (
    CallbackRequested,
    HistoryEntryAdded,
    HistoryEntryUpdated,
)
from vibe.app_server.local import (
    ClientDescriptor,
    LocalHarnessHost,
    LocalHarnessOptions,
)
from vibe.app_server.models import (
    ApprovalCallbackOutput,
    ApprovalDecision,
    ApprovalDecisionType,
    PublicCallbackEntry,
    PublicEffectEntry,
    PublicMessageEntry,
)
from vibe.app_server.protocol import ClientCapabilities, ClientInfo, SessionOptions
from vibe.app_server.session import AppServerSession
from vibe.cli.web_ui import _settings

ROOT = Path(os.environ.get("ROBO_CONSOLE_ROOT", Path(__file__).resolve().parents[3]))
STATIC = Path(__file__).parent / "static"
MAX_INSTRUCTION_LENGTH = 4000
MAX_SEED = 999999
FRAME = ROOT / ".console-data" / "preview.jpg"
CONTEXT = """You are robo. Respond concisely in Simplified Chinese: short progress updates and a final result within five lines, without repeating technical logs; keep Python identifiers unchanged. In user-facing prose call the robot 机械臂, not its internal device/model name. Operate only the connected simulator, never physical hardware. Discover its current capabilities and task before acting. For motion tasks use robo_run_policy to generate and execute a Python policy visible to the user. Acquire a lease and arm before movement. Base actions on fresh RGB-D observations, never privileged state or memorized coordinates. Independently verify the user's requested outcome using the available verifier; distinguish completion from verification failure or unknown. Stop with ACK, disarm and release after execution. For follow-up instructions reobserve the current scene, reacquire and rearm if necessary; never assume the previous pose still holds. Do not claim success without a verification report.\n"""


def _instruction_text(text: str) -> str:
    return (
        text
        .split("[robo execution context]")[0]
        .split("User instruction follows:\n")[-1]
        .strip()
    )


def _history_title(entries: list[Any]) -> str:
    for entry in entries:
        if (
            isinstance(entry, PublicMessageEntry)
            and entry.role == "user"
            and not entry.text.startswith("Operator selected robot")
        ):
            return _instruction_text(entry.text)[:80] or "机器人任务"
    return "机器人任务"


class Console:
    def __init__(self) -> None:
        self.host = LocalHarnessHost()
        self.session: AppServerSession | None = None
        self.task: asyncio.Task[None] | None = None
        self.lock = asyncio.Lock()
        self.token = secrets.token_urlsafe(32)
        self.status = "disconnected"
        self.model = ""
        self.error = ""
        self.entries: dict[str, dict[str, Any]] = {}
        self.callbacks: dict[str, PublicCallbackEntry] = {}
        self.stop_result: dict[str, Any] | None = None
        self.stop_requested = False
        self.scene = "Lift"
        self.seed = 4701
        self.session_id = str(uuid.uuid4())
        self.archive_titles: dict[str, tuple[int, str]] = {}

    async def connect(self) -> None:
        async with self.lock:
            if self.session is not None:
                return
            self.status = "connecting"
            try:
                await asyncio.to_thread(
                    _settings.prepare_profile, self.scene, self.seed
                )
                session = await self.host.start(
                    LocalHarnessOptions(
                        legacy_harness=True,
                        client=ClientDescriptor(
                            info=ClientInfo(
                                name="robo-web-console",
                                title="Robo Console",
                                version="0.1.0",
                                entrypoint="programmatic",
                            ),
                            capabilities=ClientCapabilities(
                                callback_kinds=["approval"]
                            ),
                        ),
                        session_options=SessionOptions(
                            cwd=str(ROOT),
                            enabled_tools=["robo_*"],
                            headless=True,
                            trust_workspace=True,
                        ),
                    )
                )
                setup = await session.setup_hardware(
                    device_id="mujoco-panda-1", connect=True
                )
                if setup.snapshot is None:
                    await session.close()
                    raise RuntimeError("Simulator connection did not return a snapshot")
                self.session = session
                self.session_id = session.session_id
                self.model = setup.model_name or ""
                self.status = "ready"
                self.error = ""
            except Exception as exc:
                (ROOT / ".console-data" / "last-error.txt").write_text(
                    traceback.format_exc()
                )
                await self.host.close()
                self.host = LocalHarnessHost()
                self.status = "error"
                self.error = (
                    f"机器人连接失败（{type(exc).__name__}），请检查 API 设置后重试"
                )
                raise

    def project(self, entry: Any) -> None:
        if isinstance(entry, PublicMessageEntry) and entry.role == "assistant":
            self.entries[entry.id] = dict(id=entry.id, type="message", text=entry.text)
        elif isinstance(entry, PublicEffectEntry):
            detail = entry.detail.model_dump(mode="json")
            self.entries[entry.id] = dict(
                id=entry.id,
                type="effect",
                title=entry.title,
                detail=detail,
                state=entry.state.model_dump(mode="json"),
            )
        elif isinstance(entry, PublicCallbackEntry):
            if entry.state.status == "open":
                self.callbacks[entry.callback_id] = entry
            else:
                self.callbacks.pop(entry.callback_id, None)

    async def run(self, instruction: str) -> None:
        assert self.session is not None
        self.status = "working"
        self.error = ""
        self.stop_result = None
        self.stop_requested = False
        entry_id = str(uuid.uuid4())
        self.entries[entry_id] = dict(id=entry_id, type="instruction", text=instruction)
        try:
            async for event in self.session.act(
                instruction + "\n\n[robo execution context]\n" + CONTEXT
            ):
                if isinstance(event, (HistoryEntryAdded, HistoryEntryUpdated)):
                    self.project(event.entry)
                elif isinstance(event, CallbackRequested):
                    self.project(event.callback)
            if not self.stop_requested:
                self.status = "finished"
        except Exception as exc:
            (ROOT / ".console-data" / "last-error.txt").write_text(
                traceback.format_exc()
            )
            if not self.stop_requested:
                self.status = "error"
                self.error = f"任务中断（{type(exc).__name__}），请检查模型连接，或输入新指令重试"
        finally:
            self.callbacks.clear()

    async def stop(self) -> None:
        if self.session is None:
            return
        self.stop_requested = True
        self.status = "stopping"
        try:
            result = await asyncio.wait_for(
                self.session.stop_hardware(
                    reason="Operator pressed Stop in the local console"
                ),
                timeout=15,
            )
            self.stop_result = result.model_dump(mode="json")
            await asyncio.wait_for(self.session.interrupt(), timeout=10)
            self.status = "stopped" if result.all_acknowledged else "stop_failed"
            self.error = "" if result.all_acknowledged else "停止尚未确认，请重试停止"
        except Exception:
            self.status = "stop_failed"
            self.error = "停止尚未确认，请重试停止；新任务已暂时锁定"
            raise

    async def disconnect(self) -> None:
        if self.session:
            await self.stop()
            if self.status == "stop_failed":
                raise ValueError("停止尚未确认，请重试停止后再切换")
            if self.task and not self.task.done():
                await asyncio.wait_for(asyncio.shield(self.task), timeout=15)
            await self.session.close()
        await self.host.close()
        self.host = LocalHarnessHost()
        self.session = None
        self.task = None
        self.callbacks.clear()
        self.status = "disconnected"

    async def history(self, session_id: str | None = None) -> dict[str, Any]:
        archive_host = LocalHarnessHost()
        try:
            host = await archive_host.connect(
                LocalHarnessOptions(
                    legacy_harness=True,
                    session_options=SessionOptions(cwd=str(ROOT), headless=True),
                )
            )
            if session_id is None:
                sessions = await host.list_sessions(cwd=str(ROOT))
                items = []
                for saved_session in [s for s in sessions if s.id != self.session_id][
                    :30
                ]:
                    cached = self.archive_titles.get(saved_session.id)
                    if cached and cached[0] == saved_session.updated_at:
                        title = cached[1]
                    else:
                        record = await host.read_session(saved_session.id)
                        title = _history_title(record.history or [])
                        self.archive_titles[saved_session.id] = (
                            saved_session.updated_at,
                            title,
                        )
                    items.append(
                        dict(
                            id=saved_session.id,
                            title=title,
                            updated=saved_session.updated_at,
                        )
                    )
                return {"items": items}
            saved = await host.read_session(session_id)
            projection = Console()
            for entry in saved.history or []:
                if isinstance(entry, PublicMessageEntry) and entry.role == "user":
                    if entry.text.startswith("Operator selected robot"):
                        continue
                    projection.entries[entry.id] = dict(
                        id=entry.id,
                        type="instruction",
                        text=_instruction_text(entry.text),
                    )
                else:
                    projection.project(entry)
            return {
                "session_id": session_id,
                "entries": list(projection.entries.values()),
                "has_older": saved.history_before_cursor is not None,
            }
        finally:
            await archive_host.close()

    def state(self) -> dict[str, Any]:
        return dict(
            status=self.status,
            session_id=self.session_id,
            scene=self.scene,
            seed=self.seed,
            model=self.model,
            error=self.error,
            connected=self.session is not None,
            busy=self.task is not None and not self.task.done(),
            entries=list(self.entries.values()),
            approvals=[
                dict(
                    id=key,
                    title=value.title,
                    detail=value.detail.model_dump(mode="json"),
                )
                for key, value in self.callbacks.items()
            ],
            stop=self.stop_result,
            frame_time=FRAME.stat().st_mtime if FRAME.exists() else None,
        )


console = Console()


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    yield
    if console.session:
        try:
            await console.stop()
        finally:
            if console.task and not console.task.done():
                console.task.cancel()
                await asyncio.gather(console.task, return_exceptions=True)
            await console.session.close()
    await console.host.close()


async def index(request: Request) -> Response:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


async def api(request: Request) -> Response:  # noqa: PLR0911, PLR0912, PLR0915 - explicit HTTP responses
    port = os.environ.get("ROBO_APP_PORT", "4180")
    if request.headers.get("host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
        return JSONResponse({"error": "Invalid host"}, status_code=403)
    action = request.path_params["action"]
    if request.method == "GET" and action == "history":
        return JSONResponse(
            await console.history(request.query_params.get("id")),
            headers={"Cache-Control": "no-store"},
        )
    if request.method == "GET" and action == "settings":
        return JSONResponse(
            await asyncio.to_thread(_settings.public),
            headers={"Cache-Control": "no-store"},
        )
    if request.method == "GET" and action == "state":
        return JSONResponse(
            console.state() | {"token": console.token},
            headers={"Cache-Control": "no-store"},
        )
    if request.method == "GET" and action == "frame":
        if FRAME.is_file():
            return FileResponse(
                FRAME, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
            )
        return Response(status_code=204)
    if request.method != "POST":
        return Response(status_code=405)
    if request.headers.get("origin") not in {
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
    } or not secrets.compare_digest(
        request.headers.get("x-console-token", ""), console.token
    ):
        return JSONResponse({"error": "Reload the console and retry."}, status_code=403)
    try:
        if action in {"settings", "test-settings"}:
            data = await request.json()
            settings = _settings.Settings(**data.get("settings", {}))
            if action == "test-settings":
                await _settings.test_connection(settings, data.get("api_key"))
                return JSONResponse({"ok": True})
            if console.task and not console.task.done():
                return JSONResponse(
                    {"error": "请先停止当前任务，再保存 API 设置"}, status_code=409
                )
            async with console.lock:
                await console.disconnect()
                await asyncio.to_thread(
                    _settings.save,
                    settings,
                    data.get("api_key"),
                    data.get("clear_key", False),
                )
                console.entries.clear()
                console.error = ""
                console.stop_result = None
                console.session_id = str(uuid.uuid4())
            return JSONResponse(await asyncio.to_thread(_settings.public))
        if action == "new":
            data = await request.json()
            scene = data.get("scene", console.scene)
            seed = data.get("seed", console.seed)
            if (
                scene not in _settings.SCENES
                or type(seed) is not int
                or not 0 <= seed <= MAX_SEED
            ):
                raise ValueError("场景或布局编号无效")
            if console.task and not console.task.done():
                return JSONResponse({"error": "请先停止当前任务"}, status_code=409)
            async with console.lock:
                await console.disconnect()
                console.scene, console.seed = scene, seed
                console.entries.clear()
                console.stop_result = None
                console.error = ""
                console.session_id = str(uuid.uuid4())
                FRAME.unlink(missing_ok=True)
        elif action == "connect":
            await console.connect()
        elif action == "task":
            data = await request.json()
            instruction = data.get("instruction", "").strip()
            if not instruction or len(instruction) > MAX_INSTRUCTION_LENGTH:
                return JSONResponse(
                    {"error": "请输入不超过 4,000 字的任务指令"}, status_code=400
                )
            if console.session is None or (console.task and not console.task.done()):
                return JSONResponse(
                    {"error": "请先连接机器人，并等待当前任务结束"}, status_code=409
                )
            if console.status in {"stop_failed", "stopping"}:
                return JSONResponse(
                    {"error": "停止尚未确认，暂时不能执行新指令"}, status_code=409
                )
            console.task = asyncio.create_task(console.run(instruction))
        elif action == "approve":
            data = await request.json()
            callback = console.callbacks.get(data.get("id"))
            if (
                console.session is None
                or callback is None
                or callback.detail.kind != "approval"
            ):
                return JSONResponse(
                    {"error": "这项确认已失效，请以当前任务状态为准"}, status_code=409
                )
            decision = (
                ApprovalDecisionType.APPROVE
                if data.get("approve") is True
                else ApprovalDecisionType.DENY
            )
            await console.session.respond_to_callback(
                callback.callback_id,
                ApprovalCallbackOutput(decision=ApprovalDecision(type=decision)),
            )
            console.callbacks.pop(callback.callback_id, None)
        elif action == "stop":
            await console.stop()
        else:
            return Response(status_code=404)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse(
            {
                "error": f"Operation failed ({type(exc).__name__}). Check the local server log."
            },
            status_code=500,
        )
    return JSONResponse(console.state())


app = Starlette(
    routes=[Route("/", index), Route("/api/{action}", api, methods=["GET", "POST"])],
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
