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

    def cancel(name, root, seed, source):
        assert source is None
        return DemoResult(
            name, seed, "lift_object", "replay", [], cancelled=True, error="cancelled"
        )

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
