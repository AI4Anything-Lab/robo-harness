from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

import pytest

from tests.hardware_sim._env import simulator_rendering_env


@pytest.mark.skipif(
    importlib.util.find_spec("robosuite") is None, reason="requires simulator extra"
)
@pytest.mark.timeout(180)
def test_smoke_without_video_keeps_independent_evidence(tmp_path: Path):
    root = tmp_path / "suite"
    result = subprocess.run(
        [
            str(Path(sys.executable).with_name("robo")),
            "bench",
            "smoke",
            "--no-video",
            "--json",
            "--out",
            str(root),
        ],
        cwd=tmp_path,
        text=True,
        input="",
        capture_output=True,
        timeout=160,
        env={
            **os.environ,
            **simulator_rendering_env(),
            "VIBE_HOME": str(tmp_path / "empty"),
            "ROBO_SIM_OBSERVATION_MODE": "privileged",
        },
    )
    assert result.returncode == 0, result.stderr + result.stdout
    data = json.loads(result.stdout)
    assert data == json.loads((root / "bench.json").read_text())
    assert data["planned"] == data["counts"]["passed"] == 3
    assert data["model_calls"] == 0 and not data["video"]
    assert data["observation"] == "rgbd" and data["geometry_library"] == "off"
    assert '"previews":{}' in (root / "bench.html").read_text()
    assert len(ElementTree.parse(root / "junit.xml").findall("testcase")) == 3
    for row in data["episodes"]:
        run = root / row["id"]
        assert row["verification"] == "passed" and row["clean"]
        assert row["initial_observation_sha256"] and row["checks"]
        if row["scene"] == "stack":
            assert row["motion"]["targets"] == row["motion"]["reached"] == 6
        assert row["report"] and (run / "report.html").is_file()
        assert (run / "verification.json").is_file()
        assert any((run / "evidence").iterdir())
        assert not list(run.rglob("*.mp4"))
        assert (
            json.loads((run / "result.json").read_text())["policy_sha256"]
            == data["policies"][row["scene"]]["sha256"]
        )
