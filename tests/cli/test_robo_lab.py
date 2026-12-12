from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


def run_robo(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    profile = root / "profile"
    profile.mkdir(exist_ok=True)
    (profile / "config.toml").write_text("invalid = [")
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
    return subprocess.run(
        [str(Path(sys.executable).with_name("robo")), *args],
        env={**env, "VIBE_HOME": str(profile), "HOME": str(root)},
        cwd=root,
        text=True,
        capture_output=True,
        timeout=5,
        input="",
    )


def test_list_demos_before_setup(tmp_path: Path) -> None:
    result = run_robo(tmp_path, "demo", "--list")
    assert result.returncode == 0, result.stderr
    assert all(scene in result.stdout for scene in ("lift", "stack", "pickplace"))
    assert "911" in result.stdout and "stack_objects" in result.stdout
    assert not (tmp_path / "robo-runs").exists()


def test_report_separates_fallback_and_omits_private_fields(tmp_path: Path) -> None:
    import json

    root = tmp_path / "hardware-runs"
    root.mkdir()

    def event(run, seq, kind, **payload):
        return (
            json.dumps(
                dict(
                    sequence=seq,
                    run_id=run,
                    kind=kind,
                    occurred_at="2026-11-01T10:00:00Z",
                    device_id="panda",
                    payload=payload,
                )
            )
            + "\n"
        )

    (root / "trial.jsonl").write_text(
        event(
            "trial",
            1,
            "task_verification_completed",
            criterion="lift_object",
            status="failed",
        )
        + event("trial", 2, "stop_requested", reason="PRIVATE_OPERATOR_TEXT")
        + event("trial", 3, "stop_unconfirmed", message="PRIVATE_TRANSPORT_TEXT")
    )
    (root / "bounded-cleanup.jsonl").write_text(
        event(
            "bounded-cleanup", 1, "stop_acknowledged", message="PRIVATE_TRANSPORT_TEXT"
        )
    )
    result = run_robo(tmp_path, "report", str(root), "--out", "local.html")
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "local.html").read_text()
    assert '"verification":"failed"' in html
    assert '"stop":"unconfirmed"' in html and '"fallback":"acknowledged"' in html
    assert "PRIVATE_" not in html and str(root) not in html


def test_doctor_reports_source_and_dependencies_without_reading_config(
    tmp_path: Path,
) -> None:
    import json

    result = run_robo(tmp_path, "doctor", "--json")
    assert result.returncode in (0, 1)
    data = json.loads(result.stdout)
    assert data["source"].startswith("robo-")
    assert "robosuite" in data["packages"]
    assert data["policies"] == {"lift": "ok", "stack": "ok", "pickplace": "ok"}
    assert str(tmp_path) not in result.stdout and "invalid" not in result.stdout
    assert "Vibe" in run_robo(tmp_path, "--version").stdout


def test_reused_directory_keeps_original_evidence(tmp_path: Path) -> None:
    root = tmp_path / "trial"
    root.mkdir()
    (root / "result.json").write_text("untouched")
    result = run_robo(tmp_path, "demo", "--out", str(root))
    assert result.returncode == 2
    assert (root / "result.json").read_text() == "untouched"


def test_report_refuses_ambiguous_or_incomplete_trace(tmp_path: Path) -> None:
    (tmp_path / "one.jsonl").write_text('{"secret":"PRIVATE_VALUE"}')
    (tmp_path / "two.jsonl").write_text("[]")
    result = run_robo(tmp_path, "report", ".")
    assert result.returncode == 2 and "--run" in result.stderr
    result = run_robo(tmp_path, "report", ".", "--run", "one")
    assert result.returncode == 2 and "PRIVATE_VALUE" not in result.stderr
    assert not (tmp_path / "report.html").exists()


def test_cancelled_action_invalidates_prior_pass_and_source_stays_inert(
    tmp_path: Path,
) -> None:
    import json

    policy = "a" * 32
    directory = tmp_path / "policies"
    directory.mkdir()
    (directory / f"{policy}.py").write_text('print("</script><b>PRIVATE_SOURCE</b>")')
    events = [
        (
            "task_verification_completed",
            {"criterion": "lift_object", "status": "passed"},
        ),
        ("command_started", {"action": "move_to"}),
        ("command_cancelled", {}),
    ]
    (tmp_path / "trial.jsonl").write_text(
        "".join(
            json.dumps(
                dict(
                    sequence=i,
                    run_id="trial",
                    kind=kind,
                    device_id="panda",
                    command_id=f"{policy}-01" if i > 1 else None,
                    occurred_at="2026-11-01T10:00:00Z",
                    payload=payload,
                )
            )
            + "\n"
            for i, (kind, payload) in enumerate(events, 1)
        )
    )
    result = run_robo(tmp_path, "report", ".")
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "report.html").read_text()
    assert '"verification":"unknown"' in html and '"status":"cancelled"' in html
    assert "PRIVATE_SOURCE" in html and "</script><b>PRIVATE_SOURCE" not in html
    result = run_robo(tmp_path, "report", ".", "--summary-only", "--out", "safe.html")
    assert result.returncode == 0, result.stderr
    assert "PRIVATE_SOURCE" not in (tmp_path / "safe.html").read_text()


def test_no_unlinked_source_or_report_overwrite(tmp_path: Path) -> None:
    directory = tmp_path / "policies"
    directory.mkdir()
    (directory / ("a" * 32 + ".py")).write_text("UNRELATED_SOURCE")
    (tmp_path / "example.jsonl").write_text(
        '{"sequence":1,"run_id":"example","kind":"device_connected","device_id":"panda","occurred_at":"2026-11-01T10:00:00Z"}'
    )
    assert run_robo(tmp_path, "report", ".").returncode == 0
    path = tmp_path / "report.html"
    assert "UNRELATED_SOURCE" not in path.read_text()
    path.write_text("keep")
    assert run_robo(tmp_path, "report", ".").returncode == 2
    assert path.read_text() == "keep"


def test_compare_requires_distinct_valid_seeds_before_creating_output(
    tmp_path: Path,
) -> None:
    for seeds in (("911", "911"), ("-1",), ("4294967296",)):
        result = run_robo(
            tmp_path, "compare", "lift", "--candidate", "absent.py", "--seeds", *seeds
        )
        assert result.returncode == 2 and "distinct seeds" in result.stderr
    assert not (tmp_path / "robo-runs").exists()


def test_cancelled_baseline_preserves_partial_comparison(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import json

    from vibe.cli.robo import commands
    from vibe.hardware_sim.demo import DemoResult

    policy = tmp_path / "candidate.py"
    policy.write_text("observe()")
    path = tmp_path / "pair"

    def cancel(name, root, seed, source):
        assert source is None
        return DemoResult(name, seed, "lift_object", "replay", [], error="cancelled")

    monkeypatch.setattr(commands, "_trial", cancel)
    code = commands.run_compare([
        "lift",
        "--candidate",
        str(policy),
        "--out",
        str(path),
        "--seeds",
        "1",
        "2",
        "--json",
    ])
    assert code == 130
    data = json.loads(capsys.readouterr().out)
    assert data == json.loads((path / "comparison.json").read_text())
    assert data["counts"] == {"inconclusive": 1}
    assert data["pairs"][0]["candidate"] is None
    assert "Not run" in (path / "comparison.html").read_text()


def test_unmatched_initial_observations_and_incomplete_cleanup_are_inconclusive() -> (
    None
):
    from vibe.cli.robo.commands import _verdict
    from vibe.hardware_sim.demo import DemoResult

    baseline = DemoResult(
        "lift",
        911,
        "lift_object",
        "replay",
        [],
        verification="failed",
        stop_ack=True,
        disarmed=True,
        released=True,
        closed=True,
    )
    candidate = DemoResult(
        "lift",
        911,
        "lift_object",
        "custom",
        [],
        verification="passed",
        stop_ack=True,
        disarmed=True,
        released=True,
        closed=True,
    )
    assert _verdict(baseline, candidate, matched=True) == "improvement"
    assert _verdict(baseline, candidate, matched=False) == "inconclusive"
    candidate.released = False
    assert _verdict(baseline, candidate, matched=True) == "inconclusive"
