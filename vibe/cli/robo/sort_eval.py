"""Run the versioned local sorting suite and retain every attempt and replay."""

from __future__ import annotations

import argparse
import asyncio
from html import escape
from importlib.metadata import version
import json
from pathlib import Path
import time
from typing import Any

from vibe.cli.robo.live import replay
from vibe.hardware_sim._live_plan import DEFAULT_ORDER, Control, Item
from vibe.hardware_sim._live_sort import LiveSort
from vibe.hardware_sim.live import PANDA

ORDERS: dict[str, tuple[Item, ...]] = {
    "default": DEFAULT_ORDER,
    "tall-first": ("cereal", "milk", "bread", "can"),
}
SEEDS = (2701, 2702, 2703)


def category(reason: str) -> str:
    if "isolate" in reason:
        return "perception"
    if "did not pass" in reason:
        return "verification"
    if "move_to" in reason or "waypoint" in reason:
        return "motion"
    return "runtime"


async def trial(root: Path, seed: int, order: list[Item]) -> dict[str, Any]:
    root.mkdir()
    start = time.monotonic()
    result: dict[str, Any] = {
        "seed": seed,
        "order": order,
        "status": "failed",
        "replay": root.name + "/replay.html",
    }
    with (root / "events.jsonl").open("x", encoding="utf-8") as log:

        def record(event: dict[str, Any]) -> None:
            log.write(json.dumps(event, separators=(",", ":"), allow_nan=False) + "\n")
            if event["kind"] in {"fault", "rejected", "unconfirmed"}:
                result["reason"] = event["text"]

        sim = LiveSort(root, seed, record, pace=False, order=order)
        try:
            await sim.connect()
            await sim.control(Control(action="resume", revision=sim.revision))
            if sim.task:
                await asyncio.wait_for(sim.task, timeout=240)
            # Always grade from the environment again, even on an early exit.
            report = await sim.runtime.verify(
                PANDA,
                criterion="sort_objects",
                parameters={"order": list(order)},
                run_id="live",
            )
            result["external"] = report.model_dump(mode="json")
            sim.event("audit", report.status.value, checks=result["external"])
            result["cycles"] = sim.cycle
            result["settled"] = sim.done
            if (
                report.status.value == "passed"
                and sim.status == "passed"
                and sim.done == order
            ):
                result["status"] = "passed"
            else:
                result.setdefault("reason", "Final checks did not pass")
        except Exception as exc:
            result["reason"] = str(exc) or type(exc).__name__
            sim.event("fault", result["reason"])
        finally:
            await sim.close()
            if sim.blocked or sim.runtime.close_failures:
                result.update(status="failed", reason="Unconfirmed cleanup")
    if "reason" in result:
        result["failure"] = category(result["reason"])
    replay(root)
    result["seconds"] = round(time.monotonic() - start, 2)
    return result


def write_report(root: Path, results: list[dict[str, Any]]) -> None:
    total = len(SEEDS) * len(ORDERS)
    passed = sum(row["status"] == "passed" for row in results)
    report = {
        "suite": "live-sort-v1",
        "robosuite": version("robosuite"),
        "mujoco": version("mujoco"),
        "planner": "local RGB-D",
        "model": None,
        "seeds": SEEDS,
        "orders": ORDERS,
        "scheduled": total,
        "completed": len(results),
        "passed": passed,
        "runs": results,
    }
    (root / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = []
    for row in results:
        cells = [
            str(row["seed"]),
            " → ".join(row["order"]),
            row["status"],
            str(len(row.get("settled", []))) + "/4",
            row.get("failure", ""),
            row.get("reason", ""),
        ]
        link = (
            f'<a href="{row["replay"]}">Replay</a>'
            if row.get("replay")
            else "No frames"
        )
        rows.append(
            "<tr>"
            + "".join(f"<td>{escape(cell)}</td>" for cell in cells)
            + f"<td>{link}</td></tr>"
        )
    (root / "index.html").write_text(
        f"""<!doctype html><meta charset="utf-8"><title>Robo · Sort</title>
    <style>body{{font:16px system-ui;background:#16181d;color:#eee;margin:5%}}td,th{{text-align:left;border-bottom:1px solid #43454b;padding:12px}}a{{color:#8ee4ce}}</style>
    <h1>Robo · {passed} / {total} passed</h1><p>Live sort v1 · Local RGB-D · {len(results)} completed · <a href="results.json">Evidence</a></p>
    <table><tr><th>Seed<th>Order<th>Result<th>Settled<th>Stage<th>Reason<th>Recording</tr>{"".join(rows)}</table>""",
        encoding="utf-8",
    )


async def evaluate(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = []
    write_report(root, rows)
    for seed in SEEDS:
        for name, items in ORDERS.items():
            path = root / f"{seed}-{name}"
            try:
                row = await trial(path, seed, list(items))
            except Exception as exc:
                row = {
                    "seed": seed,
                    "order": list(items),
                    "status": "failed",
                    "failure": "runtime",
                    "reason": str(exc) or type(exc).__name__,
                }
            rows.append(row)
            write_report(root, rows)
            print(path.name, row["status"], row.get("reason", ""), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    asyncio.run(evaluate(parser.parse_args().out))
