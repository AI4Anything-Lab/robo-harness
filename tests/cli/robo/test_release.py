from __future__ import annotations

import base64
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import robo_release as experiment, robo_stack100
from scripts.robo_release_study import _track_digest, _validate_track
from vibe.cli.robo import bench, commands
from vibe.cli.robo._stack import HEIGHTS, STEPS, release_policy
from vibe.hardware_sim.demo import DemoResult


def test_all_recipes_are_distinct_and_change_only_the_two_parameters():
    hashes = set()
    for mm in HEIGHTS:
        for steps in STEPS:
            source = release_policy(mm, steps)
            hashes.add(sha256(source.encode()).hexdigest())
            if control := experiment.CONTROLS.get((mm, steps)):
                assert source.encode() == robo_stack100.policy(control)
            assert source.count(f"place[2] + {mm / 1000:g}]") == 1
            assert source.endswith(f"settle_steps={steps})\n")
            assert ("two extra cycles" in source) == (steps == 5)
            restored = (
                source.replace(
                    f"place[2] + {mm / 1000:g}]", "place[2] + 0.03]"
                ).removesuffix(f"settle_steps={steps})\n")
                + "settle_steps=5)\n"
            )
            assert [
                line
                for line in restored.splitlines()
                if not line.strip().startswith("#")
            ] == [
                line
                for line in release_policy(30, 5).splitlines()
                if not line.strip().startswith("#")
            ]
    assert len(hashes) == len(HEIGHTS) * len(STEPS) == 35


@pytest.mark.parametrize(
    "mm,steps", [(23, 4), (31, 4), (24.0, 4), (29, 8), (30, 2), (30, 5.0)]
)
def test_invalid_parameters_do_not_generate_source(mm, steps):
    with pytest.raises(ValueError):
        release_policy(mm, steps)


def test_tampered_axis_is_rejected(tmp_path, monkeypatch):
    from vibe.cli.robo import _stack

    monkeypatch.setattr(_stack, "VIBE_ROOT", tmp_path / "vibe")
    (tmp_path / "examples/robo").mkdir(parents=True)
    (tmp_path / "examples/robo/stack-axis.py.txt").write_text("observe()\n")
    with pytest.raises(ValueError, match="template"):
        release_policy(29, 4)


@pytest.mark.parametrize(
    "spec",
    [
        "stack --release-mm 24",
        "stack --settle-steps 5",
        "stack --release-mm 31 --settle-steps 3",
        "stack --release-mm 29 --settle-steps 8",
        "stack --release-mm 26.5 --settle-steps 4",
        "lift --release-mm 24 --settle-steps 5",
        "pickplace --release-mm 24 --settle-steps 5",
        "stack --release-mm 30 --settle-steps 5 --baseline other",
        "stack --release-mm 24 --settle-steps 5 --candidate other",
        "stack --settle-steps 5 --candidate other",
        "stack",
    ],
)
def test_compare_rejects_ambiguous_or_unsupported_recipe(spec, tmp_path):
    with pytest.raises(SystemExit) as exc:
        commands.run_compare([
            *spec.split(),
            "--seeds",
            "42",
            "--out",
            str(tmp_path / "pair"),
        ])
    assert exc.value.code == 2 and not list(tmp_path.iterdir())


def test_recipe_comparison_reproduces_any_seed(tmp_path: Path, monkeypatch, capsys):
    seen = []

    def trial(name, path, seed, source, **kwargs):
        seen.append((seed, source))
        return DemoResult(
            name,
            seed,
            "stack_objects",
            "custom",
            [sha256(source.encode()).hexdigest()],
            initial_observation_sha256="a" * 64,
            verification="passed",
            stop_ack=True,
            disarmed=True,
            released=True,
            closed=True,
        ), None

    monkeypatch.setattr(commands, "_trial", trial)
    root = tmp_path / "pair"
    flags = "stack --seeds 2025 2200 --release-mm 29 --settle-steps 4 --orbit"
    assert commands.run_compare([*flags.split(), "--json", "--out", str(root)]) == 0
    expected = [release_policy(30, 5), release_policy(29, 4)]
    assert seen == [(s, p) for s in (2025, 2200) for p in expected]
    data = json.loads(capsys.readouterr().out)
    assert data["release"] == {"mm": 29, "steps": 4}
    assert data["counts"] == {"both_passed": 2}
    summary = (root / "comparison.md").read_text()
    assert "./robo compare " + flags in summary
    for source in expected:
        assert sha256(source.encode()).hexdigest() in summary
    assert "candidate.py" not in summary and str(tmp_path) not in summary
    assert (
        "Axis (30 mm, 5 steps) vs. 29 mm, 4 steps"
        in (root / "comparison.html").read_text()
    )


def assets(name: str):
    return json.loads((robo_stack100.ROOT / f"docs/assets/{name}.json").read_bytes())


def test_all_followup_trials_match_the_declared_layouts_and_policies():
    starts = {}
    total = 0
    for study in ("stack100", "stack-release", "stack-recovery"):
        for key, suite in assets(study)["suites"].items():
            observations = suite["initial_observation_sha256"]
            assert starts.setdefault(key, observations) == observations
            assert len(set(observations)) == len(observations) == 100
            assert suite["first_seed"] == bench.SUITES[key]["stack"][0]
            for name, run in suite["runs"].items():
                source = robo_stack100.policy(name)
                plan = bench._plan(key, {"stack": source.decode()}, False)
                assert run["policy_sha256"] == sha256(source).hexdigest()
                assert run["plan_sha256"] == plan["plan_sha256"]
                assert len(run["results"]) == len(plan["episodes"]) == 100
                assert Counter(r["status"] for r in run["results"]) == Counter(
                    run["counts"]
                )
                for row in run["results"]:
                    assert row["clean"] is True
                    if row["status"] != "error":
                        passed = row["released"] == row["stable"] == "passed"
                        assert passed == (row["status"] == "passed")
                        if passed:
                            assert row["stable_cycles"] >= 20
                    total += 1
    assert total == 1700 and len(starts) == 4


def test_filter_changes_only_the_2297_result():
    release = assets("stack-release")["suites"]
    recovery = assets("stack-recovery")["suites"]
    changed = []
    for name, suite in recovery.items():
        selected = release.get(name, suite)["runs"]["selected"]
        filtered = suite["runs"]["trim"]
        assert filtered["counts"]["passed"] == 100
        for i, (before, after) in enumerate(
            zip(selected["results"], filtered["results"], strict=True)
        ):
            if before != after:
                changed.append((
                    suite["first_seed"] + i,
                    before["cycles"],
                    after["cycles"],
                    after["stable_cycles"],
                ))
    assert changed == [(2297, 0, 153, 22)]


def test_portable_grid_preserves_every_recorded_pose_sample_and_source():
    grid = assets("stack-release")["grid"]
    assert grid["selected"] == [29, 4]
    assert (
        experiment.choose(grid["rows"])["policy_sha256"]
        == sha256(robo_stack100.policy("selected")).hexdigest()
    )
    assert [(r["mm"], r["steps"]) for r in grid["rows"]] == [
        (m, s) for m in HEIGHTS for s in STEPS
    ]
    assert sum(r["status"] == "passed" for r in grid["rows"]) == 27
    with ZipFile(robo_stack100.ROOT / "docs/assets/robo-lab.zip") as archive:
        data = json.loads(
            archive
            .read("robo-lab.html")
            .split(b'id="data">', 1)[1]
            .split(b"</script>", 1)[0]
        )
    sweep = data["sweep"]
    pair = next(c for c in data["cases"] if c["seed"] == grid["seed"])
    assert pair["initial"] == grid["initial_observation_sha256"]
    assert sweep["selected"] == grid["selected"]
    axis = pair["tracks"][0]
    common = base64.b64decode(axis["poses"], validate=True)[: sweep["prefix"]]
    for row in grid["rows"]:
        band = sweep["bands"][str(row["mm"])]
        variant = band["variants"][str(row["steps"])]
        poses = (common + base64.b64decode(band["poses"], validate=True))[
            : variant["bytes"]
        ]
        frames = dict(axis["samples"])
        frames.update({int(i): v for i, v in band["samples"].items()})
        track = dict(
            variant["track"],
            poses=base64.b64encode(poses).decode(),
            samples=[[i, frames[i]] for i in variant["frames"]],
        )
        _validate_track(track, row)
        assert _track_digest(track) == row["track_sha256"]
        assert (
            len(poses) == (row["cycles"] + 1) * len(data["geometry"]["bodies"]) * 7 * 4
        )
        assert track["samples"][-1][0] == row["cycles"]
    for study in ("stack-release", "stack-recovery"):
        for key, suite in assets(study)["suites"].items():
            scores = sweep["scores"][key]
            assert scores["first_seed"] == suite["first_seed"]
            for policy, record in suite["runs"].items():
                assert scores["runs"][policy]["counts"] == record["counts"]
                assert scores["runs"][policy]["results"] == [
                    {k: r[k] for k in ("status", "cycles", "stable_cycles")}
                    for r in record["results"]
                ]
