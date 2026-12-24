"""Local index for completed simulator recordings. Independent of agent transcripts."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vibe.hardware_sim._live_plan import Order

type Scene = Literal["Stack", "PickPlaceAll"]

_ID = r"[a-f0-9]{32}"


class WorkspaceCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scene: Scene = "Stack"
    order: Order | None = None
    studio: Literal["new", "rename", "pin"]
    current: str = Field(pattern=f"^{_ID}$")
    target: str = Field(default="", max_length=32)
    seed: int = Field(default=1203, ge=0, lt=2**32)
    title: str = Field(default="", max_length=72)


class Entry(BaseModel):
    scene: Scene = "Stack"
    order: Order | None = None
    id: str = Field(pattern=f"^{_ID}$")
    seed: int
    created: str
    title: str = ""
    status: str = "ready"
    cycles: int = 0
    pinned: bool = False
    # Old recordings have no marker. Keep them visible.
    started: bool = True


class Library:
    """Only expose recordings made in this explicitly selected studio directory."""

    def __init__(self, root: Path, seed: int, scene: Scene = "Stack") -> None:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = root
        self.catalog: dict[str, Entry] = {}
        for directory in root.iterdir():
            if not re.fullmatch(_ID, directory.name) or directory.is_symlink():
                continue
            try:
                data = Entry.model_validate_json((directory / "task.json").read_bytes())
                if data.id == directory.name and self._recording(data.id).is_file():
                    self.catalog[data.id] = data
            except (OSError, ValidationError):
                continue
        self.create(seed, scene=scene)

    def _recording(self, key: str) -> Path:
        return self.root / key / "events.jsonl"

    def read(self, key: str) -> bytes | None:
        if key not in self.catalog or key == self.current.id:
            return None
        path = self._recording(key)
        if path.is_symlink() or path.parent.is_symlink():
            return None
        try:
            if path.stat().st_size > 64 * 1024 * 1024:
                return None
            return path.read_bytes()
        except OSError:
            return None

    def create(
        self,
        seed: int,
        title: str = "",
        scene: Scene = "Stack",
        order: Order | None = None,
    ) -> None:
        self.current = Entry(
            scene=scene,
            order=order,
            id=uuid4().hex,
            seed=seed,
            title=title.strip(),
            started=bool(title.strip()),
            created=datetime.now(UTC).isoformat(),
        )
        self.directory = self.root / self.current.id
        self.directory.mkdir(mode=0o700)
        self.catalog[self.current.id] = self.current
        self.save(self.current)

    def save(self, item: Entry) -> None:
        dest = self.root / item.id / "task.json"
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(item.model_dump_json(), encoding="utf-8")
        tmp.replace(dest)

    def update(self, cmd: WorkspaceCommand) -> None:
        item = self.catalog.get(cmd.target)
        if not item or (self.root / item.id).is_symlink():
            raise ValueError("Unknown recording")
        if cmd.studio == "pin":
            item.pinned = not item.pinned
        elif cmd.title.strip():
            item.title = cmd.title.strip()
        item.started = True
        self.save(item)

    def observe(self, event: dict[str, Any]) -> None:
        item = self.current
        if event["kind"] in {"applied", "preview", "measured"} and event.get("order"):
            item.order = event["order"]
            self.save(item)
        source = event.get("source")
        if (
            event["kind"] in {"input", "note"}
            and source in {"text", "voice", "realtime", "button", "pointer"}
            and (not item.started or not item.title)
        ):
            title = event.get("text", "").strip()
            action = event.get("action")
            if action in {"stop", "resume", "reset", "verify"} or (
                source in {"button", "pointer"} and title == action
            ):
                title = ""
            if not item.started or title:
                item.started = True
                item.title = item.title or title[:72]
                self.save(item)
        if event["kind"] in {
            "result",
            "command",
            "unconfirmed",
            "stopped",
            "connected",
            "preview",
            "fault",
        }:
            # A redundant stop is a device receipt, not a new task outcome.
            if event["kind"] == "stopped" and item.status in {"passed", "failed"}:
                return
            item.status = event["status"]
            item.cycles = event["cycle"]
            self.save(item)

    def snapshot(self) -> dict[str, Any]:
        items = sorted(
            self.catalog.values(), key=lambda x: (x.pinned, x.created), reverse=True
        )
        return {
            "kind": "library",
            "current": self.current.id,
            "items": [i.model_dump() for i in items],
        }
