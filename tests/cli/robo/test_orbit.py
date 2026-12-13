from __future__ import annotations

import base64
import gzip
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

import pytest

from vibe.cli.robo.commands import run_compare
from vibe.cli.robo.orbit import _track, build_case
from vibe.hardware_sim._orbit import OrbitCapture
from vibe.hardware_sim.demo import saved_policies


def test_orbit_only_accepts_stack(tmp_path: Path):
    with pytest.raises(SystemExit) as error:
        run_compare([
            "lift",
            "--seeds",
            "1",
            "--orbit",
            "--candidate",
            "none",
            "--out",
            str(tmp_path / "pair"),
        ])
    assert error.value.code == 2
    assert not (tmp_path / "pair").exists()


def test_unmatched_captures_are_rejected_before_loading_meshes():
    with pytest.raises(ValueError, match="aligned"):
        build_case(
            {"same_observation": False}, ({}, {}), (OrbitCapture(), OrbitCapture())
        )
    with pytest.raises(ValueError, match="capture"):
        _track({"count": 34}, OrbitCapture())
    with pytest.raises(ValueError, match="capture"):
        _track({"count": 1, "scene": "stack", "fps": 40}, OrbitCapture(frames=[1]))


def test_incomplete_capture_cannot_be_resumed():
    capture = OrbitCapture()
    capture.record(None)
    assert capture.failed and not capture.frames and capture.model is None


def test_published_lab_covers_both_failures_and_successes():
    root = Path(__file__).resolve().parents[3]
    with ZipFile(root / "docs/assets/robo-lab.zip") as archive:
        assert archive.namelist() == ["robo-lab.html"]
        html = archive.read("robo-lab.html").decode()
    assert all(token not in html for token in ("/Users/", "file:///", "/private/var/"))
    template = root / "vibe/cli/robo"
    bundle = gzip.decompress((template / "orbit.js.gz").read_bytes()).decode()
    before, after = (
        (template / "orbit.html")
        .read_text()
        .replace("<!--ROBO_SCRIPT-->", bundle)
        .split("<!--ROBODATA-->")
    )
    assert html.startswith(before) and html.endswith(after)
    data = json.loads(html[len(before) : -len(after)])
    assert data["version"] == 1 and data["curated"]
    assert {case["seed"]: case["verdict"] for case in data["cases"]} == {
        1203: "improvement",
        1204: "inconclusive",
        1217: "inconclusive",
        1225: "improvement",
        2025: "improvement",
        2297: "improvement",
    }
    assert data["benchmark"] == json.loads(
        (root / "docs/assets/stack100.json").read_bytes()
    )
    geometry = data["geometry"]
    assert geometry["bodies"][-2:] == ["cubeA_main", "cubeB_main"]
    width = 7 * len(geometry["bodies"]) * 4
    for mesh in geometry["meshes"]:
        points = base64.b64decode(mesh["points"], validate=True)
        faces = base64.b64decode(mesh["faces"], validate=True)
        assert len(points) % 6 == len(faces) % 6 == 0
        assert max(i for (i,) in struct.iter_unpack("<H", faces)) < len(points) // 6
    for case in data["cases"]:
        first = []
        assert len(bytes.fromhex(case["initial"])) == 32
        for side, source in zip(case["tracks"], case["files"], strict=True):
            poses = base64.b64decode(side["poses"], validate=True)
            end = side["actions"][-1]["end"] if side["actions"] else 0
            assert len(poses) == width * (1 + end)
            first.append(poses[:width])
            assert side["fps"] == 20
            assert side["samples"][0][0] == 0
            assert side["samples"][-1][0] == end
            if not side["actions"]:
                assert case["seed"] == 2297 and source == "selected"
                assert side["verification"] == "failed"
            expected = (
                [(root / f"examples/robo/stack-{source}.py.txt").read_text()]
                if source
                else saved_policies("stack")
            )
            assert [item["source"] for item in side["policies"]] == expected
            for action in side["actions"]:
                assert (
                    0 < action["line"] <= len(expected[action["policy"]].splitlines())
                )
            for item in side["policies"]:
                assert (
                    hashlib.sha256(item["source"].encode()).hexdigest() == item["hash"]
                )
        assert first[0] == first[1]


def test_stationary_pose_needs_verified_evidence():
    from vibe.cli.robo.comparison import replay_ready

    trial = dict(
        scene="stack",
        clean=True,
        cancelled=False,
        error=None,
        verification="failed",
        actions=0,
        cycles=0,
        policy_sha256=["a" * 64],
    )
    pair = dict(seed=2297, baseline=trial, candidate=trial, same_observation=True)
    still = dict(
        scene="stack",
        seed=2297,
        verification="failed",
        actions=[],
        policies=[{"hash": "a" * 64}],
        synced=False,
        count=2,
        frames=[[0, "first"], [1, "stop"]],
    )
    assert not replay_ready(pair, still, still)
    assert replay_ready(pair, still, still, allow_still=True)
    for change in (
        dict(count=3),
        dict(actions=[{}]),
        dict(frames=[[0, "first"]]),
        dict(policies=[]),
    ):
        assert not replay_ready(pair, {**still, **change}, still, allow_still=True)
    for change in (
        dict(clean=False),
        dict(cancelled=True),
        dict(actions=1),
        dict(cycles=1),
        dict(error="cancelled"),
        dict(verification="unknown"),
    ):
        modified = {**pair, "baseline": {**trial, **change}}
        assert not replay_ready(modified, still, still, allow_still=True)
