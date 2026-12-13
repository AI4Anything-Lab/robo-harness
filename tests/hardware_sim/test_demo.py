from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.hardware_sim._env import simulator_rendering_env

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("robosuite") is None, reason="requires simulator extra"
)


def demo(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    profile = root / "empty"
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "TMPDIR", "LANG"}}
    return subprocess.run(
        [
            str(Path(sys.executable).with_name("robo")),
            "demo",
            *args,
            "--out",
            "trial",
            "--json",
        ],
        cwd=root,
        input="",
        text=True,
        capture_output=True,
        timeout=80,
        env={
            **env,
            **simulator_rendering_env(),
            "HOME": str(root),
            "VIBE_HOME": str(profile),
            "ROBO_SIM_OBSERVATION_MODE": "privileged",
        },
    )


def test_real_demo_replays_original_lift_without_profile(tmp_path: Path) -> None:
    result = demo(tmp_path)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["mode"] == "replay" and data["seed"] == 911
    assert data["observation"] == "rgbd" and data["model_calls"] == 0
    assert data["policy_sha256"] == [
        "3db8e1605be2150af097d69e9fea41b2e2ecc8969cacb29e658166c951c5cc8f"
    ]
    assert data["verification"] == "passed"
    assert data["stop_ack"] and data["disarmed"] and data["released"] and data["closed"]
    root = tmp_path / "trial"
    assert json.loads((root / "result.json").read_text()) == data
    assert next((root / "recordings").glob("*.mp4")).stat().st_size > 100
    assert (
        json.loads((root / "verification.json").read_text())["criterion"]
        == "lift_object"
    )
    html = (root / "report.html").read_text()
    assert '"synced":true' in html and '"origin":"independent"' in html
    assert data["actions"] > 0 and data["cycles"] > 0
    assert not (tmp_path / "empty" / "config.toml").exists()

    from vibe.cli.robo.report import build_report

    verification = root / "verification.json"
    other = {**json.loads(verification.read_text()), "device_id": "other-device"}
    verification.write_text(json.dumps(other))
    mismatched = build_report(root, summary_only=True)
    assert mismatched["verification"] == "unknown"
    assert all(check["origin"] != "independent" for check in mismatched["checks"])


def test_paired_comparison_reports_regression_and_keeps_both_runs(
    tmp_path: Path,
) -> None:
    candidate = tmp_path / "observe.py"
    candidate.write_text("observe()")
    result = subprocess.run(
        [
            str(Path(sys.executable).with_name("robo")),
            "compare",
            "lift",
            "--seeds",
            "911",
            "--candidate",
            str(candidate),
            "--json",
            "--out",
            "pair",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        input="",
        timeout=90,
        env={
            **os.environ,
            **simulator_rendering_env(),
            "VIBE_HOME": str(tmp_path / "empty"),
        },
    )
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)
    assert data["counts"]["regression"] == 1
    index = (tmp_path / "pair" / "comparison.html").read_text()
    assert "regression" in index and "911/candidate/report.html" in index
    assert "911/baseline/report.html" in index and str(tmp_path) not in index
    pair = data["pairs"][0]
    assert pair["same_observation"] is True
    assert pair["baseline"]["verification"] == "passed"
    assert pair["candidate"]["verification"] == "failed"
    assert pair["candidate"]["stop_ack"] and pair["candidate"]["released"]
    for name in ("baseline", "candidate"):
        assert (tmp_path / "pair" / "911" / name / "report.html").exists()


def test_long_recording_includes_action_end_frames(tmp_path: Path) -> None:
    result = demo(tmp_path, "pickplace")
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "trial/report.html").read_text()
    data = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
    assert data["synced"] and len(data["frames"]) < data["count"]
    assert {a["end"] for a in data["actions"]} <= {i for i, _ in data["frames"]}


def test_rejected_policy_keeps_source_without_dispatch(tmp_path: Path) -> None:
    policy = tmp_path / "reject.py"
    policy.write_text("observe()\nimport os\n")
    result = demo(tmp_path, "--policy", str(policy))
    assert result.returncode == 1, result.stderr
    data = json.loads(result.stdout)
    assert data["actions"] == 0 and data["error"] == "unsafe_policy"
    assert data["error_line"] == 2 and data["verification"] == "not_verified"
    assert data["stop_ack"] and data["disarmed"] and data["released"] and data["closed"]
    assert "import os" in (tmp_path / "trial" / "report.html").read_text()


def test_stack_candidate_uses_a_fresh_scene(tmp_path: Path) -> None:
    policy = Path(__file__).parents[2] / "examples/robo/stack-rgbd.py.txt"
    result = demo(tmp_path, "stack", "--policy", str(policy), "--seed", "1203")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["mode"] == "custom" and data["passed"]
    assert data["actions"] == 9 and data["model_calls"] == 0


def test_compare_writes_a_portable_replay_with_both_clocks(tmp_path: Path) -> None:
    policy = Path(__file__).parents[2] / "examples/robo/stack-rgbd.py.txt"
    candidate = tmp_path / "private-name.py"
    candidate.write_text(policy.read_text() + "\n# </script><b>inert</b>\n")
    path = tmp_path / "pair"
    result = subprocess.run(
        [
            str(Path(sys.executable).with_name("robo")),
            "compare",
            "stack",
            "--orbit",
            "--seeds",
            "1203",
            "--candidate",
            str(candidate),
            "--out",
            str(path),
            "--json",
        ],
        input="",
        capture_output=True,
        text=True,
        timeout=90,
        env={
            **os.environ,
            **simulator_rendering_env(),
            "VIBE_HOME": str(tmp_path / "empty"),
        },
    )
    pair = json.loads(result.stdout)["pairs"][0]
    assert 'href="1203/replay.html"' in (path / "comparison.html").read_text()
    assert 'href="1203/orbit.html"' in (path / "comparison.html").read_text()
    orbit = (path / "1203/orbit.html").read_text()
    assert str(path) not in orbit and "private-name" not in orbit
    assert "</script><b>inert" not in orbit
    bundle = json.loads(orbit.split('id="data">', 1)[1].split("</script>", 1)[0])
    assert not bundle["curated"] and len(bundle["cases"]) == 1
    case = bundle["cases"][0]
    assert case["initial"] == pair["baseline"]["initial_observation_sha256"]
    assert case["verdict"] == pair["verdict"]
    assert case["tracks"][1]["policies"][0]["source"] == candidate.read_text()
    page = (path / "1203/replay.html").read_text()
    assert "private-name" not in page and str(path) not in page
    assert "</script><b>inert" not in page and "inert" in page
    replay = json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])
    assert replay["verdict"] == pair["verdict"]
    for side in ("baseline", "candidate"):
        track = replay[side]
        assert track["frames"][0][0] == 0
        assert track["frames"][-1][0] == track["count"] - 1
        assert track["actions"][-1]["end"] == pair[side]["cycles"]
        assert track["verification"] == pair[side]["verification"]
        assert track["fps"] > 0
        assert track["policies"][0]["hash"] == pair[side]["policy_sha256"][0]


@pytest.mark.parametrize("phase", ["disarm", "release_lease", "aclose"])
@pytest.mark.asyncio
async def test_interrupt_during_cleanup_preserves_confirmation(
    tmp_path: Path, monkeypatch, phase: str
) -> None:
    import asyncio

    from vibe.core.hardware.simulator import DeterministicSimulatorAdapter
    from vibe.hardware_sim import demo as module
    from vibe.hardware_sim.demo import HardwareRuntime, simulate

    monkeypatch.setattr(module, "PANDA", "sim-arm-1")
    monkeypatch.setattr(
        module,
        "RobosuiteSimulatorAdapter",
        lambda **kwargs: DeterministicSimulatorAdapter(),
    )
    reached = asyncio.Event()
    proceed = asyncio.Event()
    original = getattr(HardwareRuntime, phase)

    async def paused(*args, **kwargs):
        reached.set()
        await proceed.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(HardwareRuntime, phase, paused)
    task = asyncio.create_task(
        simulate(
            "lift", root=tmp_path / "trial", seed=911, viewer=False, policy="observe()"
        )
    )
    await asyncio.wait_for(reached.wait(), timeout=3)
    task.cancel()
    proceed.set()
    result = await task
    # The deterministic adapter has no Lift verifier. A prior error and a
    # subsequent interrupt are both evidence and must survive the teardown.
    assert result.error == "unsupported_verification"
    assert result.cancelled
    assert result.clean and not result.passed
