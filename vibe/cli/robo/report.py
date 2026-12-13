"""Build a portable, read-only report from hardware artifacts, never chat history."""

from __future__ import annotations

import base64
from collections.abc import Iterator
import hashlib
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Any

from vibe.core.hardware import HardwarePolicyStep, RunEvent, VerificationReport

_XYZ_DIMENSIONS = 3
_MAX_FRAMES = 180
_MAX_SOURCE = 32 * 1024
_MAX_PREVIEW_SIZE = 384
_POLICY_ID = re.compile(r"[0-9a-f]{32}")
_SAFE_LABEL = re.compile(r"[a-zA-Z0-9_-]{1,64}")
_STOP = {
    "stop_requested": "pending",
    "stop_acknowledged": "acknowledged",
    "stop_unconfirmed": "unconfirmed",
}


def _file(path: Path, base: Path) -> bool:
    return path.is_file() and path.resolve().is_relative_to(base.resolve())


def _lines(path: Path) -> Iterator[str]:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield line


def _label(value: object, default: str = "unknown") -> str:
    return value if isinstance(value, str) and _SAFE_LABEL.fullmatch(value) else default


def _events(root: Path, run: str | None) -> tuple[list[RunEvent], str]:
    traces = {p.stem: p for p in root.glob("*.jsonl") if _file(p, root)}
    fallback = traces.pop("bounded-cleanup", None)
    if run is None and len(traces) == 1:
        run = next(iter(traces))
    if run is None or run not in traces:
        raise ValueError(
            "Select a hardware-runs directory with one trace or use --run ID to select a .jsonl file."
        )
    events = [RunEvent.model_validate_json(line) for line in _lines(traces[run])]
    if not events or any(
        e.run_id != run or e.sequence != i for i, e in enumerate(events, 1)
    ):
        raise ValueError("The trace is empty, incomplete or mixes different runs.")
    devices = {e.device_id for e in events if e.device_id}
    if len(devices) != 1:
        raise ValueError("A report requires one device per trace.")
    status = "unknown"
    if fallback and len(traces) == 1:
        for line in _lines(fallback):
            event = RunEvent.model_validate_json(line)
            if event.device_id in devices and event.run_id == "bounded-cleanup":
                status = _STOP.get(event.kind, status)
    return events, status


def _outcomes(events: list[RunEvent]) -> dict[str, Any]:
    stop = verification = "unknown"
    criterion = verification_id = None
    disarmed = released = False
    checks = []
    for e in events:
        if e.kind in {
            "device_connected",
            "device_reconnected",
            "device_armed",
            "lease_acquired",
            "command_started",
        }:
            stop, disarmed, released = "unknown", False, False
            verification, verification_id = "unknown", None
        if e.kind == "task_verification_completed":
            status = e.payload.get("status")
            verification = (
                status
                if isinstance(status, str)
                and status in {"passed", "failed", "inconclusive"}
                else "unknown"
            )
            criterion = _label(e.payload.get("criterion"))
            verification_id = e.payload.get("verification_id")
            checks.append({
                "criterion": criterion,
                "status": verification,
                "id": verification_id,
            })
        elif e.kind == "device_disarmed":
            disarmed = True
        elif e.kind == "lease_released":
            released = True
        stop = _STOP.get(e.kind, stop)
    return dict(
        verification=verification,
        verification_id=verification_id,
        criterion=criterion,
        stop=stop,
        disarmed=disarmed,
        released=released,
        checks=checks,
    )


def _xyz(value: object) -> list[float] | None:
    if (
        not isinstance(value, list)
        or len(value) != _XYZ_DIMENSIONS
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
    ):
        return None
    return value


def _action(step: HardwarePolicyStep, number: int) -> dict[str, Any]:
    receipt = step.output if isinstance(step.output, dict) else {}
    result = receipt.get("result")
    result = result if isinstance(result, dict) else {}
    motion = result.get("motion")
    motion = motion if isinstance(motion, dict) else {}
    state = result.get("state")
    state = state if isinstance(state, dict) else {}
    error = motion.get("error_max_m")
    cycles = motion.get("cycles")
    end = state.get("control_cycles_used")
    return {
        "name": _label(step.name),
        "line": step.line,
        "policy": number,
        "target": _xyz(motion.get("target_xyz")),
        "position": _xyz(motion.get("position_xyz")),
        "reason": _label(motion.get("reason"), ""),
        "cycles": cycles if type(cycles) is int else None,
        "end": end if type(end) is int else None,
        "error": round(error * 1000, 3)
        if isinstance(error, (int, float))
        and not isinstance(error, bool)
        and math.isfinite(error)
        else None,
        "reached": motion.get("reached")
        if isinstance(motion.get("reached"), bool)
        else None,
    }


def _policies(
    directory: Path, events: list[RunEvent], *, private: bool, expected: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any], set[str]]:
    # Link receipts by their actual command IDs. A directory can contain other trials.
    ids = list(
        dict.fromkeys(
            e.command_id.partition("-")[0]
            for e in events
            if e.command_id and _POLICY_ID.fullmatch(e.command_id.partition("-")[0])
        )
    )
    # A policy rejected before dispatch has no command IDs. Never guess from
    # an unrelated file in an audit directory.
    if not ids and len(expected) == 1:
        ids = [
            p.stem
            for p in directory.glob("*.py")
            if _POLICY_ID.fullmatch(p.stem)
            and _file(p, directory)
            and p.stat().st_size <= _MAX_SOURCE
            and hashlib.sha256(p.read_bytes()).hexdigest() == expected[0]
        ][:1]
    policies = []
    actions = {}
    checks = set()
    for i, policy_id in enumerate(ids):
        source = directory / f"{policy_id}.py"
        trace = directory / f"{policy_id}.steps.jsonl"
        text = ""
        if _file(source, directory) and source.stat().st_size <= _MAX_SOURCE:
            text = source.read_bytes().decode()
        if expected and (
            i >= len(expected)
            or hashlib.sha256(text.encode()).hexdigest() != expected[i]
        ):
            text = ""
        policies.append({
            "source": text if private else "",
            "hash": hashlib.sha256(text.encode()).hexdigest() if text else None,
        })
        if not _file(trace, directory):
            continue
        for line in _lines(trace):
            step = HardwarePolicyStep.model_validate_json(line)
            if not isinstance(step.output, dict):
                continue
            command = step.output.get("command_id")
            verification = step.output.get("verification_id")
            if (
                step.kind == "action"
                and isinstance(command, str)
                and command.startswith(policy_id + "-")
            ):
                actions[command] = _action(step, i)
            if step.kind == "verification" and isinstance(verification, str):
                checks.add(verification)
    return policies, actions, checks


def _timeline(events: list[RunEvent], receipts: dict[str, Any]) -> list[dict[str, Any]]:
    terminal = {
        e.command_id: e.kind.removeprefix("command_")
        for e in events
        if e.command_id
        and e.kind
        in {
            "command_cancelled",
            "command_completed",
            "command_failed",
            "command_unknown",
        }
    }
    actions = []
    end = 0
    for event in events:
        if event.kind != "command_started":
            continue
        item = receipts.get(
            event.command_id or "",
            {"name": _label(event.payload.get("action")), "status": "unknown"},
        )
        item["status"] = terminal.get(event.command_id or "", "unknown")
        if item.get("end") is not None:
            end = item["end"]
        elif item.get("cycles") is not None:
            end += item["cycles"]
        item["end"] = end
        actions.append(item)
    return actions


def _preview(root: Path, ends: set[int]) -> dict[str, Any]:
    videos = [
        p for p in (root / "recordings").glob("**/mujoco-panda-*.mp4") if _file(p, root)
    ]
    if len(videos) != 1:
        return {}
    try:
        import cv2
    except ImportError:
        return {}
    capture = cv2.VideoCapture(str(videos[0]))
    try:
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = capture.get(cv2.CAP_PROP_FPS)
        if count < 1 or not math.isfinite(fps) or fps <= 0:
            return {}
        stride = math.ceil(count / _MAX_FRAMES)
        frames = []
        for index in range(count):
            if not capture.grab():
                break
            if index % stride and index != count - 1 and index not in ends:
                continue
            ok, image = capture.retrieve()
            if not ok:
                continue
            if max(image.shape[:2]) > _MAX_PREVIEW_SIZE:
                scale = _MAX_PREVIEW_SIZE / max(image.shape[:2])
                image = cv2.resize(image, (0, 0), fx=scale, fy=scale)
            ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])
            if ok:
                frames.append([index, base64.b64encode(jpeg.tobytes()).decode("ascii")])
        if not frames or frames[0][0] != 0 or frames[-1][0] != count - 1:
            return {}
        return dict(frames=frames, fps=fps, count=count)
    except (cv2.error, ValueError, OverflowError):
        return {}
    finally:
        capture.release()


def _details(root: Path, data: dict[str, Any], device_id: str) -> None:
    path = root / "verification.json"
    if not _file(path, root):
        return
    report = VerificationReport.model_validate_json(path.read_bytes())
    if (
        report.device_id == device_id
        and report.verification_id == data["verification_id"]
        and report.status == data["verification"]
        and report.criterion == data["criterion"]
    ):
        data["details"] = [
            {
                "name": _label(c.name),
                "status": c.status.value,
                "expected": c.expected,
                "cycles": c.observed
                if c.name == "stable_stack" and type(c.observed) is int
                else None,
            }
            for c in report.checks
        ]


def _demo_metadata(root: Path, run: str) -> dict[str, Any]:
    path = root / "result.json"
    if not _file(path, root):
        return {}
    meta = json.loads(path.read_text())
    if (
        not isinstance(meta, dict)
        or run not in {"lift", "stack", "pickplace"}
        or meta.get("scene") != run
        or _label(meta.get("mode")) not in {"replay", "custom", "new_seed"}
        or type(meta.get("seed")) is not int
    ):
        return {}
    data = {k: meta[k] for k in ("scene", "mode", "seed")}
    for key in ("error", "cleanup_error"):
        if meta.get(key):
            data[key] = _label(meta[key])
    for key in ("closed", "cancelled"):
        if type(meta.get(key)) is bool:
            data[key] = meta[key]
    if type(meta.get("error_line")) is int:
        data["error_line"] = meta["error_line"]
    elapsed = meta.get("elapsed_seconds")
    if (
        isinstance(elapsed, int | float)
        and not isinstance(elapsed, bool)
        and math.isfinite(elapsed)
    ):
        data["elapsed_seconds"] = elapsed
    hashes = meta.get("policy_sha256")
    if isinstance(hashes, list) and all(isinstance(h, str) for h in hashes):
        data["policy_sha256"] = hashes
    return data


def build_report(
    root: Path,
    *,
    run: str | None = None,
    policies: Path | None = None,
    summary_only: bool = False,
) -> dict[str, Any]:
    events, fallback = _events(root, run)
    data = _outcomes(events)
    single = sum(p.name != "bounded-cleanup.jsonl" for p in root.glob("*.jsonl")) == 1
    directory = policies or root / "policies"
    if policies is None and not directory.resolve().is_relative_to(root.resolve()):
        raise ValueError(
            "Policy directory is outside this run. Select it explicitly with --policies."
        )
    meta = _demo_metadata(root, events[0].run_id) if single else {}
    expected = meta.pop("policy_sha256", [])
    sources, receipts, internal = _policies(
        directory, events, private=not summary_only, expected=expected
    )
    actions = _timeline(events, receipts)
    data.update(
        policies=sources,
        actions=actions,
        fallback=fallback,
        mode="trace",
        summary_only=summary_only,
    )
    data.update(meta)
    _details(root, data, next(e.device_id for e in events if e.device_id))
    if meta and (data.get("error") or "details" not in data):
        data["verification"] = "unknown"
    ends = [a["end"] for a in actions]
    if single and not summary_only:
        data.update(_preview(root, set(ends)))
    data["synced"] = bool(
        ends
        and set(ends).issubset(index for index, _ in data.get("frames", []))
        and all(
            "line" in a
            and a["name"] != "home"
            and a["status"] in {"completed", "failed"}
            for a in actions
        )
        and sorted(ends) == ends
        and ends[-1] + 2 == data.get("count")
    )
    final_id = data.pop("verification_id")
    for check in data["checks"]:
        vid = check.pop("id")
        check["origin"] = (
            "policy"
            if isinstance(vid, str) and vid in internal
            else "independent"
            if vid and vid == final_id and "details" in data
            else "runtime"
        )
    if summary_only:
        data.pop("details", None)
        for action in actions:
            action.pop("target", None)
            action.pop("position", None)
    return data


def write_report(
    root: Path,
    output: Path,
    *,
    run: str | None = None,
    policies: Path | None = None,
    summary_only: bool = False,
) -> dict[str, Any]:
    data = build_report(root, run=run, policies=policies, summary_only=summary_only)
    write_page(output, "report.html", data)
    return data


def write_page(
    output: Path, template_name: str, data: dict[str, Any], *, script: str | None = None
) -> None:
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    template = Path(__file__).with_name(template_name).read_text(encoding="utf-8")
    if script is not None:
        template = template.replace("<!--ROBO_SCRIPT-->", script)
    # Link only after the write succeeds. An existing destination stays intact.
    with NamedTemporaryFile(dir=output.parent, delete_on_close=False) as handle:
        handle.close()
        temp = Path(handle.name)
        temp.write_text(template.replace("<!--ROBODATA-->", payload), encoding="utf-8")
        output.hardlink_to(temp)
