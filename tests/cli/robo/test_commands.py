from __future__ import annotations

from pathlib import Path


def test_cancelled_baseline_preserves_partial_comparison(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import json

    from vibe.cli.robo import commands
    from vibe.hardware_sim.demo import DemoResult

    policy = tmp_path / "candidate.py"
    policy.write_text("observe()")
    path = tmp_path / "pair"

    def cancel(name, root, seed, source, *, orbit_capture=None):
        assert source is None
        return DemoResult(
            name, seed, "lift_object", "replay", [], cancelled=True, error="cancelled"
        ), None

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
    summary = (path / "comparison.md").read_text()
    assert "1 of 2" in summary and "Not run" in summary
    assert "cancelled" in summary and "inconclusive" in summary
    assert str(tmp_path) not in summary
    assert "observe()" not in summary
    assert "--seeds 1 2" in summary


def test_compare_custom_baseline_preserves_identity_and_hides_paths(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import hashlib
    import json

    from vibe.cli.robo import commands
    from vibe.hardware_sim.demo import DemoResult

    baseline = tmp_path / "PRIVATE-baseline.py"
    candidate = tmp_path / "PRIVATE-candidate.py"
    baseline.write_text("observe()\n# PRIVATE LEFT")
    candidate.write_text("observe()\n# PRIVATE RIGHT")
    root = tmp_path / "results"
    sources = []

    def run(name, path, seed, policy, *, orbit_capture=None):
        sources.append(policy)
        return DemoResult(
            name,
            seed,
            "stack_objects",
            "custom",
            [hashlib.sha256(policy.encode()).hexdigest()],
            initial_observation_sha256="f" * 64,
            verification="passed",
            stop_ack=True,
            disarmed=True,
            released=True,
            closed=True,
        ), None

    monkeypatch.setattr(commands, "_trial", run)
    assert (
        commands.run_compare([
            "stack",
            "--baseline",
            str(baseline),
            "--candidate",
            str(candidate),
            "--out",
            str(root),
            "--seeds",
            "42",
            "--json",
        ])
        == 0
    )
    assert sources == [baseline.read_text(), candidate.read_text()]
    assert json.loads(capsys.readouterr().out)["counts"] == {"both_passed": 1}
    summary = (root / "comparison.md").read_text()
    for p in (baseline, candidate):
        assert hashlib.sha256(p.read_bytes()).hexdigest() in summary
    assert "--baseline baseline.py" in summary
    assert "--candidate candidate.py" in summary
    assert "both_passed" in summary
    html = (root / "comparison.html").read_text()
    assert "Custom baseline" in html
    assert "PRIVATE" not in html + summary and str(tmp_path) not in html + summary
    assert "replay.html" not in html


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


def test_observation_digest_requires_complete_finite_panda_readings() -> None:
    from vibe.hardware_sim.demo import initial_observation_digest

    state = dict(
        perception={
            "surface_frame": {"rgbd_sha256": "1" * 64, "calibration_sha256": "a" * 64}
        },
        joint_positions=[1.0] * 7,
        gripper_positions=[0.0, 0.0],
    )
    assert initial_observation_digest(state)
    for key in ("joint_positions", "gripper_positions"):
        for invalid in (
            None,
            [],
            [float("nan")] * len(state[key]),
            [True] * len(state[key]),
            [0.0],
        ):
            assert initial_observation_digest({**state, key: invalid}) is None
