from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts import robo_stack100 as evidence
from vibe.cli.robo import bench


def published():
    return json.loads((evidence.ROOT / "docs/assets/stack100.json").read_bytes())


def test_all_published_results_match_the_declared_plans():
    data = published()
    assert data["version"] == 1
    assert set(data["suites"]) == set(evidence.SUITES)
    episodes = 0
    for suite, record in data["suites"].items():
        first, names = evidence.SUITES[suite]
        assert first == record["first_seed"]
        assert list(record["runs"]) == list(names)
        hashes = record["initial_observation_sha256"]
        assert len(set(hashes)) == len(hashes) == 100
        assert all(len(bytes.fromhex(h)) == 32 for h in hashes)
        for name, run in record["runs"].items():
            source = evidence.policy(name)
            plan = bench._plan(suite, {"stack": source.decode()}, False)
            assert run["policy_sha256"] == sha256(source).hexdigest()
            assert plan["plan_sha256"] == run["plan_sha256"]
            assert len(run["results"]) == len(plan["episodes"]) == 100
            assert Counter(r["status"] for r in run["results"]) == Counter(
                run["counts"]
            )
            for row in run["results"]:
                episodes += 1
                assert row["clean"] is True
                if row["status"] == "error":
                    assert row["error"] == "action_failed"
                    assert row["reason"] == "step_limit"
                    assert row["released"] is row["stable"] is None
                else:
                    assert row["error"] is None
                    ok = row["released"] == row["stable"] == "passed"
                    assert ok == (row["status"] == "passed")
                    if ok:
                        assert row["stable_cycles"] >= 20
    assert episodes == 700


def test_publication_keeps_the_tuning_layout_and_cost():
    suites = published()["suites"]
    runs = suites["stack100"]["runs"]
    assert [r["counts"]["passed"] for r in runs.values()] == [78, 83, 92, 99, 100]
    assert [r["counts"]["error"] for r in runs.values()] == [7, 0, 7, 0, 0]
    assert [
        runs[n]["results"][25]["stable_cycles"] for n in ("rgbd", "axis", "gentle")
    ] == [12, 14, 25]
    later = suites["stack-next100"]["runs"]
    assert all(r["counts"]["passed"] == 100 for r in later.values())
    cycles = {
        key: sum(r["cycles"] for r in run["results"]) for key, run in later.items()
    }
    assert cycles == {"axis": 14269, "gentle": 14352}


def sample_run():
    plan = bench._plan("stack100", {"stack": "observe()"}, False)
    plan.update(planned=100, counts={"passed": 100})
    for i, row in enumerate(plan["episodes"]):
        row.update(
            initial_observation_sha256=f"{i:064x}",
            clean=True,
            cleanup=dict(evidence.CLEAN),
            report=True,
            status="passed",
            verification="passed",
            motion=None,
            cycles=135,
            error=None,
            checks=[
                dict(name="official_stack_released", status="passed", cycles=None),
                dict(name="stable_stack", status="passed", cycles=24),
            ],
        )
    return plan


@pytest.mark.parametrize(
    "fault",
    ["seed", "stability", "cleanup", "missing", "policy", "plan", "totals", "start"],
)
def test_reader_refuses_inconsistent_evidence(tmp_path: Path, fault: str):
    path = tmp_path / "bench.json"
    data = sample_run()
    path.write_text(json.dumps(data))
    digest = evidence.read_run(path, "stack100")["policy_sha256"]
    row = data["episodes"][12]
    if fault == "seed":
        row["seed"] += 1
    elif fault == "stability":
        row["checks"][1]["cycles"] = 19
    elif fault == "cleanup":
        row["cleanup"]["closed"] = False
    elif fault == "missing":
        data["episodes"].pop()
    elif fault == "policy":
        digest = "0" * 64
    elif fault == "plan":
        data["geometry_library"] = "other"
    elif fault == "totals":
        data["counts"]["passed"] -= 1
    else:
        row["initial_observation_sha256"] = ""
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        evidence.read_run(path, "stack100", digest)


def test_unmatched_and_stopped_episodes_do_not_become_improvements(
    tmp_path: Path, capsys
):
    data = sample_run()
    rows = data["episodes"]
    starts = published()["suites"]["stack100"]["initial_observation_sha256"]
    for row, start in zip(rows, starts, strict=True):
        row["initial_observation_sha256"] = start
    rows[25]["initial_observation_sha256"] = "0" * 64
    rows[3].update(
        status="error",
        verification="not_verified",
        error="action_failed",
        checks=[],
        motion={"reason": "step_limit"},
    )
    data["counts"] = {"passed": 99, "error": 1}
    (tmp_path / "bench.json").write_text(json.dumps(data))
    evidence.compare(tmp_path, "axis")
    output = " ".join(capsys.readouterr().out.split())
    assert "unmatched 1 2025 inconclusive 1 2003 improved 0 regressed 0" in output
    assert "98 shared passes" in output
