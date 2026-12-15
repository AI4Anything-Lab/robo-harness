"""Serve one interactive, local Panda simulation and write a standalone replay."""

from __future__ import annotations

import argparse
import asyncio
from collections import deque
import contextlib
from http import HTTPStatus
import json
from pathlib import Path
import secrets
import sys
from typing import Any, TextIO
import webbrowser

from pydantic import ValidationError
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from vibe.cli.robo.commands import _output, require_simulator
from vibe.hardware_sim._live_plan import Control
from vibe.hardware_sim.live import LiveStack

_HOST = "127.0.0.1"
_MAX_EVENTS = 128
_MAX_BYTES = 64 * 1024 * 1024
_MAX_PORT = 65535


def page() -> str:
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for name in ("voice", "live"):
        template = template.replace(
            f"/* {name}.js */",
            Path(__file__).with_name(name + ".js").read_text(encoding="utf-8"),
        )
    return template


def replay(root: Path) -> Path:
    """Embed only serialized events as inert data. A replay has no live transport."""
    path = root / "replay.html"
    before, after = page().split("<!-- recording -->")
    with (
        path.open("w", encoding="utf-8") as output,
        (root / "events.jsonl").open(encoding="utf-8") as log,
    ):
        output.write(before + '<script id="recording" type="application/json">[')
        for index, line in enumerate(log):
            if index:
                output.write(",")
            output.write(line.replace("<", r"\u003c"))
        output.write("]</script>" + after)
    return path


class Stream:
    """Coalesce pending camera frames only. Record all events before transmission."""

    def __init__(self, log: TextIO) -> None:
        self.log = log
        self.pending: deque[tuple[bool, str]] = deque()
        self.wake = asyncio.Event()
        self.overflow = False
        self.size = 0

    def publish(self, event: dict[str, Any]) -> None:
        if self.overflow:
            return
        data = json.dumps(event, allow_nan=False, separators=(",", ":"))
        frame = event["kind"] == "frame"
        if frame and self.pending and self.pending[-1][0]:
            self.pending.pop()
        self.size += len(data) + 1
        if self.size > _MAX_BYTES or len(self.pending) >= _MAX_EVENTS:
            self.overflow = True
        else:
            self.log.write(data + "\n")
            self.log.flush()
            self.pending.append((frame, data))
        self.wake.set()

    async def send(self, ws: ServerConnection) -> None:
        try:
            while True:
                await self.wake.wait()
                self.wake.clear()
                while self.pending and not self.overflow:
                    _, data = self.pending.popleft()
                    await ws.send(data)
                if self.overflow:
                    await ws.close(1008, "Recording or backlog limit reached")
                    return
        except ConnectionClosed:
            return


class Session:
    def __init__(self, root: Path, seed: int) -> None:
        self.root = root
        self.seed = seed
        self.path = "/" + secrets.token_urlsafe(24)
        self.host = ""
        self.claimed = False
        self.done = asyncio.Event()
        self.failed = False

    def request(self, ws: ServerConnection, request: Request) -> Response | None:
        headers = request.headers
        if headers.get_all("Host") != [self.host] or request.path != self.path:
            return ws.respond(HTTPStatus.NOT_FOUND, "Not found")
        if "Upgrade" in headers:
            if headers.get_all("Origin") != ["http://" + self.host]:
                return ws.respond(HTTPStatus.FORBIDDEN, "Local browser required")
            return None
        response = ws.respond(HTTPStatus.OK, page())
        del response.headers["Content-Type"]
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; "
            f"connect-src ws://{self.host} https://api.openai.com; media-src blob:"
        )
        return response

    async def handle(self, ws: ServerConnection) -> None:
        if self.claimed:
            await ws.close(1008, "Session already in use")
            return
        self.claimed = True
        try:
            with (self.root / "events.jsonl").open("x", encoding="utf-8") as log:
                await self._drive(ws, Stream(log))
        except Exception as exc:
            self.failed = True
            print(f"Live session failed: {exc}", file=sys.stderr)
            with contextlib.suppress(ConnectionClosed):
                await ws.close(1011, "Simulator error. Check the terminal.")
        finally:
            self.done.set()

    async def _drive(self, ws: ServerConnection, stream: Stream) -> None:
        sim = LiveStack(self.root, self.seed, stream.publish)
        sender = asyncio.create_task(stream.send(ws))
        try:
            await sim.connect()
            async for raw in ws:
                if stream.overflow:
                    break
                try:
                    cmd = Control.model_validate_json(raw)
                except ValidationError:
                    sim.event("rejected", "Invalid instruction")
                    continue
                await sim.control(cmd)
        except ConnectionClosed:
            pass
        finally:
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sender
            await sim.close()
            self.failed = (
                stream.overflow or sim.blocked or bool(sim.runtime.close_failures)
            )


async def run_server(session: Session, port: int, *, launch: bool) -> None:
    async with serve(
        session.handle,
        _HOST,
        port,
        process_request=session.request,
        compression=None,
        max_size=4096,
        max_queue=8,
        close_timeout=2,
    ) as server:
        session.host = f"{_HOST}:{server.sockets[0].getsockname()[1]}"
        url = f"http://{session.host}{session.path}"
        print(
            f"Robo Live · MuJoCo · seed {session.seed}\n{url}\nClose the tab to finish. Local recording in {session.root}",
            flush=True,
        )
        if launch:
            await asyncio.to_thread(webbrowser.open, url)
        await session.done.wait()


def run_live(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="robo live",
        description="Control a local MuJoCo Panda in one browser tab. Closing the tab saves a replay.",
    )
    parser.add_argument("--seed", type=int, default=1203)
    parser.add_argument(
        "--port", type=int, default=0, help="Loopback port (default: automatic)"
    )
    parser.add_argument("--out", type=Path, help="New session directory")
    parser.add_argument("--open", action="store_true", help="Open the local browser")
    args = parser.parse_args(argv)
    try:
        if not 0 <= args.seed < 2**32 or not 0 <= args.port <= _MAX_PORT:
            raise ValueError("Choose a 32-bit unsigned seed and port 0–65535.")
        require_simulator()
        root = _output(args.out, "live")
        root.mkdir(parents=True, mode=0o700, exist_ok=False)
        session = Session(root, args.seed)
        try:
            asyncio.run(run_server(session, args.port, launch=args.open))
        except KeyboardInterrupt:
            print("Session closed.")
        if (root / "events.jsonl").is_file():
            print(f"Replay   {replay(root)}")
        if session.failed:
            print(
                "Session ended early. Check the recording and hardware trace.",
                file=sys.stderr,
            )
            return 1
    except (OSError, ValueError) as exc:
        print(f"robo live: {exc}", file=sys.stderr)
        return 2
    return 0
