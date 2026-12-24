from __future__ import annotations

import io
import json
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


def test_chat_history_preserves_first_turn_and_excludes_empty_switches(tmp_path: Path):
    library = Library(tmp_path, 1203)
    empty = library.current.id
    (library.directory / "events.jsonl").write_text("{}\n")
    library.observe({"kind": "note", "source": "playback", "text": "audio ready"})
    library.create(2702, scene="PickPlaceAll")
    current = library.current.id
    (library.directory / "events.jsonl").write_text("{}\n")
    library.observe({"kind": "note", "source": "text", "text": "现在到哪了"})
    library.observe({
        "kind": "input",
        "source": "button",
        "action": "preview",
        "text": "预览",
    })
    reopened = Library(tmp_path, 1203)
    assert reopened.catalog[current].started
    assert reopened.catalog[current].title == "现在到哪了"
    assert not reopened.catalog[empty].started
    assert reopened.read(empty) is not None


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


def test_new_sort_recording_keeps_order_on_reopen(tmp_path: Path):
    lib = Library(tmp_path, 1203)
    lib.create(2702, scene="PickPlaceAll", order=["milk", "can", "bread", "cereal"])
    task = lib.current.id
    (lib.directory / "events.jsonl").write_text("{}\n")
    other = Library(tmp_path, 1203)
    assert other.catalog[task].scene == "PickPlaceAll"
    assert other.catalog[task].order == ["milk", "can", "bread", "cereal"]
    assert other.current.scene == "Stack"


def test_eval_counts_all_runs_and_links_failures(tmp_path: Path):
    import json

    from vibe.cli.robo.sort_eval import write_report

    write_report(
        tmp_path,
        [
            {
                "order": ["milk", "bread", "can", "cereal"],
                "seed": 2702,
                "status": "failed",
                "reason": "<failure>",
                "replay": "2702-default/replay.html",
            }
        ],
    )
    data = json.loads((tmp_path / "results.json").read_text())
    assert (data["passed"], data["completed"], data["scheduled"]) == (0, 1, 6)
    page = (tmp_path / "index.html").read_text()
    assert "2702-default/replay.html" in page and "&lt;failure&gt;" in page


def test_status_changes_publish_without_renaming_and_stop_keeps_result(tmp_path: Path):
    from vibe.cli.robo.live import Session

    library = Library(tmp_path, 1203)
    (library.directory / "events.jsonl").write_text("{}\n")
    library.current.title = "Hover"
    library.current.started = True
    session = Session(library.directory, 1203, library)
    stream = Stream(io.StringIO())
    publish = session._publisher(stream)
    for kind, status, expected in [
        ("preview", "preview", "preview"),
        ("command", "running", "running"),
        ("result", "passed", "passed"),
        ("stopped", "stopped", "passed"),
        ("preview", "preview", "preview"),
        ("command", "running", "running"),
        ("result", "failed", "failed"),
        ("stopped", "stopped", "failed"),
        ("unconfirmed", "unconfirmed", "unconfirmed"),
    ]:
        publish({"kind": kind, "status": status, "cycle": 12})
        assert library.current.status == expected
        snapshots = [
            json.loads(data)
            for _, data in stream.pending
            if json.loads(data)["kind"] == "library"
        ]
        assert snapshots[-1]["items"][0]["status"] == expected
    reopened = Library(tmp_path, 2025)
    assert reopened.catalog[library.current.id].status == "unconfirmed"
