from __future__ import annotations

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from vibe.cli.robo import bench
from vibe.hardware_sim.demo import DemoResult


@pytest.fixture(autouse=True)
def fake_dependencies(monkeypatch):
    monkeypatch.setattr(bench, "require_simulator", lambda: None)


def trial(name: str, root: Path, seed: int, source: str | None, **kwargs):
    return DemoResult(
        name,
        seed,
        "stack_objects",
        "custom",
        [],
        initial_observation_sha256="f" * 64,
        verification="passed",
        actions=2,
        cycles=12,
        stop_ack=True,
        disarmed=True,
        released=True,
        closed=True,
    ), None


def test_suite_declares_plan_and_keeps_failures(tmp_path, monkeypatch, capsys):
    root = tmp_path / "eval"
    policy = tmp_path / "PRIVATE.py"
    policy.write_text("observe()\n# PRIVATE")
    seen = []

    def run(name, path, seed, source, **kwargs):
        plan = json.loads((root / "plan.json").read_text())
        assert len(plan["episodes"]) == 5
        assert source == "observe()\n# PRIVATE"
        assert plan["policies"][name]["sha256"] == [
            hashlib.sha256(source.encode()).hexdigest()
        ]
        result, _ = trial(name, path, seed, source)
        seen.append(seed)
        if seed == 1202:
            policy.write_text("changed during run")
        if seed == 1203:
            result.verification = "failed"
        if seed == 1204:
            result.verification = "not_verified"
            result.error = "action_failed"
            result.error_line = 56
        if seed == 1217:
            result.released = False
        return result, None

    monkeypatch.setattr(bench, "_trial", run)
    code = bench.run_bench([
        "stack",
        "--policy",
        f"stack={policy}",
        "--out",
        str(root),
        "--json",
    ])
    assert code == 1 and seen == [1202, 1203, 1204, 1217]
    data = json.loads(capsys.readouterr().out)
    assert data == json.loads((root / "bench.json").read_text())
    assert data["counts"]["passed"] == 1 and data["planned"] == 5
    assert [item["status"] for item in data["episodes"]] == [
        "passed",
        "failed",
        "error",
        "cleanup_failed",
        "not_run",
    ]
    assert data["episodes"][3]["verification"] == "passed"
    assert not data["episodes"][3]["cleanup"]["released"]
    assert data["scenes"]["stack"]["planned"] == 5
    for filename in ["bench.json", "plan.json", "bench.md", "junit.xml", "bench.html"]:
        text = (root / filename).read_text()
        assert str(tmp_path) not in text and "PRIVATE" not in text
    junit = ElementTree.parse(root / "junit.xml").getroot()
    assert junit.get("tests") == "5" and junit.get("errors") == "2"
    assert junit.get("skipped") == "1" and junit.get("failures") == "1"
    assert "1 / 5" in (root / "bench.md").read_text()


def test_cancelled_episode_keeps_remaining_seeds(tmp_path, monkeypatch, capsys):
    def cancel(*args, **kwargs):
        result, _ = trial(*args, **kwargs)
        result.cancelled = True
        return result, None

    monkeypatch.setattr(bench, "_trial", cancel)
    code = bench.run_bench(["--out", str(tmp_path / "run"), "--json"])
    assert code == 130
    data = json.loads(capsys.readouterr().out)
    assert data["counts"]["cancelled"] == 1 and data["counts"]["not_run"] == 2
    assert data["counts"]["passed"] == 0


@pytest.mark.parametrize(
    "flags",
    [
        ["--policy", "unknown=file.py"],
        ["--policy", "lift=missing.py"],
        ["--policy", "stack="],
        ["--policy", "stack=first.py", "--policy", "stack=second.py"],
    ],
)
def test_invalid_policy_creates_no_run(tmp_path, flags):
    root = tmp_path / "run"
    with pytest.raises(SystemExit) as error:
        bench.run_bench(["stack", "--out", str(root), *flags])
    assert error.value.code == 2
    assert not root.exists()


def test_existing_output_is_untouched(tmp_path):
    original = tmp_path / "plan.json"
    original.write_text("keep")
    with pytest.raises(SystemExit) as error:
        bench.run_bench(["smoke", "--out", str(tmp_path)])
    assert error.value.code == 2 and original.read_text() == "keep"
    assert list(tmp_path.iterdir()) == [original]


def test_preflight_precedes_output(tmp_path, monkeypatch):
    def missing():
        raise ValueError("missing simulator")

    monkeypatch.setattr(bench, "require_simulator", missing)
    with pytest.raises(SystemExit) as error:
        bench.run_bench(["--out", str(tmp_path / "empty")])
    assert error.value.code == 2 and not list(tmp_path.iterdir())


def test_checkpoints_distinguish_unknown_and_stopped(tmp_path, monkeypatch):
    root = tmp_path / "suite"

    def incomplete(name, path, seed, source, **kwargs):
        saved = json.loads((root / "bench.json").read_text())
        if name == "lift":
            assert saved["counts"]["not_run"] == 3
            result, _ = trial(name, path, seed, source)
            result.verification = "not_verified"
            return result, None
        assert saved["counts"]["unverified"] == 1
        raise RuntimeError(f"private path {tmp_path}")

    monkeypatch.setattr(bench, "_trial", incomplete)
    assert bench.run_bench(["--out", str(root)]) == 1
    rows = json.loads((root / "bench.json").read_text())["episodes"]
    assert [r["status"] for r in rows] == ["unverified", "error", "not_run"]
    assert rows[1]["error"] == "RuntimeError" and not rows[1]["clean"]


def test_plan_identity_and_preview_isolation(tmp_path, monkeypatch):
    def run(name, path, seed, source, **kwargs):
        result, _ = trial(name, path, seed, source)
        frames = (
            [[i, f"preview{i}"] for i in range(29)] if kwargs["record_video"] else []
        )
        return result, {
            "frames": frames,
            "details": [{"name": "</script>", "status": "passed"}],
        }

    monkeypatch.setattr(bench, "_trial", run)
    plans = []
    for video in [True, False]:
        root = tmp_path / str(video)
        assert (
            bench.run_bench(["--out", str(root), *([] if video else ["--no-video"])])
            == 0
        )
        raw = (root / "bench.json").read_text()
        plans.append(json.loads(raw)["plan_sha256"])
        assert "preview0" not in raw
        html = (root / "bench.html").read_text()
        embedded = html.split('id="data">', 1)[1].split("</script>", 1)[0]
        preview = json.loads(embedded)["previews"]
        if video:
            frames = preview["lift-911"]
            assert (
                len(frames) == 9
                and frames[0] == "preview0"
                and frames[-1] == "preview28"
            )
        else:
            assert not preview
    assert plans[0] == plans[1]
    assert plans[0] != bench._plan("smoke", {"lift": "observe()"}, True)["plan_sha256"]
