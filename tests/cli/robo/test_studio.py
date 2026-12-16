from __future__ import annotations

import io
from pathlib import Path

from pydantic import ValidationError
import pytest

from vibe.cli.robo._studio import Library, WorkspaceCommand
from vibe.cli.robo.live import Stream


def test_reopen_keeps_named_tasks_and_pins_but_excludes_active_task(tmp_path: Path):
    library = Library(tmp_path, 1203)
    first = library.current.id
    events = library.directory / "events.jsonl"
    events.write_bytes(b'{"kind":"frame"}\n')
    library.update(
        WorkspaceCommand(
            studio="rename", current=first, target=first, title="复现换目标"
        )
    )
    library.update(WorkspaceCommand(studio="pin", current=first, target=first))
    assert library.read(first) is None
    again = Library(tmp_path, 2025)
    assert again.current.seed == 2025 and again.current.id != first
    assert again.read(first) == events.read_bytes()
    assert again.snapshot()["items"][0]["title"] == "复现换目标"
    assert again.read("../events.jsonl") is None
    assert again.read("unknown") is None


def test_export_never_records_other_task_metadata(tmp_path: Path):
    library = Library(tmp_path, 1203)
    library.current.title = "private task"
    log = io.StringIO()
    stream = Stream(log)
    stream.publish(library.snapshot())
    stream.publish({"kind": "frame", "time": 0})
    assert "private task" not in log.getvalue()
    assert "private task" in stream.pending[0][1]


def test_task_selection_and_seed_validation(tmp_path: Path):
    library = Library(tmp_path, 1203)
    with pytest.raises(ValidationError):
        WorkspaceCommand(studio="new", current=library.current.id, seed=-1)
    with pytest.raises(ValueError, match="Unknown recording"):
        library.update(
            WorkspaceCommand(
                studio="rename",
                current=library.current.id,
                target="missing",
                title="new",
            )
        )
    assert not library.current.title
