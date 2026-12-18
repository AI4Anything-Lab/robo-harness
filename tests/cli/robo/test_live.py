from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from vibe.cli.robo.live import Session, Stream, replay, run_live


def test_pending_camera_coalescing_keeps_full_record_and_control_order():
    log = io.StringIO()
    stream = Stream(log)
    events = ["frame", "frame", "stopping", "stopped", "frame", "frame"]
    for i, kind in enumerate(events):
        stream.publish({"kind": kind, "frame": i})
    assert [json.loads(item)["frame"] for _, item in stream.pending] == [1, 2, 3, 5]
    assert [json.loads(item)["kind"] for item in log.getvalue().splitlines()] == events


def test_recorded_utterance_cannot_break_out_of_data(tmp_path: Path):
    text = "</script><script>throw 1</script>"
    (tmp_path / "events.jsonl").write_text(json.dumps({"text": text}) + "\n")
    html = replay(tmp_path).read_text()
    assert text not in html
    data = html.split('id="recording" type="application/json">')[1].split("</script>")[
        0
    ]
    assert json.loads(data) == [{"text": text}]


@pytest.mark.asyncio
async def test_session_rejects_foreign_origin_and_wrong_path(tmp_path: Path):
    session = Session(tmp_path, 1203)
    async with serve(
        session.handle, "127.0.0.1", 0, process_request=session.request
    ) as server:
        session.host = f"127.0.0.1:{server.sockets[0].getsockname()[1]}"
        for path, origin, status in [
            (session.path, "https://example.org", 403),
            ("/", "http://" + session.host, 404),
            (session.path, None, 403),
        ]:
            with pytest.raises(InvalidStatus) as exc:
                await connect("ws://" + session.host + path, origin=origin, proxy=None)
            assert exc.value.response.status_code == status
        assert not session.claimed


def test_avoid_reusing_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("vibe.cli.robo.live.require_simulator", lambda: None)
    assert run_live(["--out", str(tmp_path)]) == 2
    assert not list(tmp_path.iterdir())


def test_full_recording_still_delivers_stop_and_new_frames(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("vibe.cli.robo.live._MAX_BYTES", 32)
    log = io.StringIO()
    stream = Stream(log)
    stream.publish({"kind": "frame", "image": "x" * 40})
    stream.publish({"kind": "stopping"})
    stream.publish({"kind": "stopped", "acknowledged": True})
    stream.publish({"kind": "frame", "frame": 4})
    rows = [json.loads(data) for _, data in stream.pending]
    assert [row["kind"] for row in rows] == [
        "note",
        "frame",
        "stopping",
        "stopped",
        "frame",
    ]
    assert rows[-2]["acknowledged"] and not stream.overflow
    assert not log.getvalue()
