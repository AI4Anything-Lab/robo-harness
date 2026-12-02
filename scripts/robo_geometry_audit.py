"""Offline geometry comparison: explicit coverage, errors and assumption profiles."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from vibe.core.hardware._geometry import H1_BUNDLE_SHA256, checked_h1, resting_geometry
from vibe.core.hardware.capabilities.geometry_v2 import surface_geometry


def analytic_samples() -> list[dict[str, Any]]:
    """Known synthetic geometry; never simulator truth passed into a live actor."""
    samples = []
    dimensions = {
        "box": (0.04, 0.04, 0.04),
        "bar": (0.16, 0.03, 0.025),
        "plate": (0.14, 0.10, 0.006),
        "cylinder": (0.06, 0.06, 0.06),
        "ring": (0.11, 0.11, 0.02),
    }
    for shape, (width, depth, height) in dimensions.items():
        if shape in {"cylinder", "ring"}:
            radii = [0.01, 0.02, 0.03] if shape == "cylinder" else [0.035, 0.045, 0.055]
            cloud = [
                [
                    r * math.cos(k * math.pi / 12),
                    r * math.sin(k * math.pi / 12),
                    0.82 + height,
                ]
                for r in radii
                for k in range(24)
            ]
        else:
            cloud = [
                [width * x / 10, depth * y / 10, 0.82 + height]
                for x in range(-5, 6)
                for y in range(-5, 6)
            ]
        samples.append({
            "id": shape,
            "points": cloud,
            "arguments": {"support_z": 0.82},
            "scorer_only": {"height_m": height, "base_z_m": 0.82},
            "explicit_prior_diagnostic": {
                "support_z": 0.82,
                "known_height": height,
                "top_observed": True,
            },
            "reference_kind": "analytic fixture; identical declared height priors only in separate diagnostic",
        })
    return samples


def compare(
    sample: dict[str, Any], arguments: dict[str, Any], profile: str
) -> dict[str, Any]:
    # No scorer_only lookup until BOTH algorithms have returned. Priors are an
    # explicit, separately labeled input; never inferred from the scoring labels.
    old = resting_geometry(
        sample["points"],
        **{k: v for k, v in arguments.items() if k in {"support_z", "known_height"}},
    )
    new = surface_geometry(sample["points"], **arguments).model_dump(mode="json")
    truth = sample["scorer_only"]
    errors = {}
    for method, estimates in [
        ("h1", {"height_m": old["height"], "base_z_m": old["base_z"]}),
        ("candidate", new["inferred"]),
    ]:
        errors[method] = {
            key: None
            if truth.get(key) is None or estimates.get(key) is None
            else abs(estimates[key] - truth[key])
            for key in ["height_m", "base_z_m"]
        }
    return {
        "id": sample["id"],
        "profile": profile,
        "arguments": arguments,
        "reference_kind": sample["reference_kind"],
        "input_sha256": hashlib.sha256(
            json.dumps(sample["points"], sort_keys=True).encode()
        ).hexdigest(),
        "h1": old,
        "candidate": new,
        "errors_m": errors,
    }


def challenge_checks() -> list[dict[str, Any]]:
    """Check refusal boundaries and expose a mixed-object identifiability limit."""
    patch = [[x / 100, y / 100, 0.84] for x in range(-5, 6) for y in range(-5, 6)]
    side = [[0.0, y / 100, 0.82 + z * 0.003] for y in range(-5, 6) for z in range(1, 6)]
    cases = [
        (
            "duplicate_points",
            [[0.0, 0.0, 0.84]] * 128,
            {"known_height": 0.02, "top_observed": True},
            "unknown",
        ),
        (
            "collinear",
            [[i / 100, 0.0, 0.84] for i in range(30)],
            {"known_height": 0.02, "top_observed": True},
            "unknown",
        ),
        (
            "occluded_top",
            side,
            {"known_height": 0.02, "top_observed": False},
            "unknown",
        ),
        (
            "contact_is_explicit",
            patch,
            {"support_z": 0.82, "top_observed": True, "resting_on_support": True},
            "conditional",
        ),
        (
            "lifted_known_height",
            [[x, y, z + 0.12] for x, y, z in patch],
            {"support_z": 0.82, "known_height": 0.02, "top_observed": True},
            "conditional",
        ),
        (
            "lifted_conflicts_with_contact",
            [[x, y, z + 0.12] for x, y, z in patch],
            {
                "support_z": 0.82,
                "known_height": 0.02,
                "top_observed": True,
                "resting_on_support": True,
            },
            "inconsistent",
        ),
        (
            "mixed_height_background",
            patch[:100] + [[i / 100, 0.0, 0.95] for i in range(20)],
            {"known_height": 0.02, "top_observed": True},
            "inconsistent",
        ),
        (
            "points_below_support",
            patch[:100] + [[i / 100, 0.0, 0.79] for i in range(20)],
            {"support_z": 0.82, "top_observed": True, "resting_on_support": True},
            "inconsistent",
        ),
        (
            "same_height_two_clusters_not_detectable",
            patch[:55] + [[x + 0.4, y, z] for x, y, z in patch[:55]],
            {"known_height": 0.02, "top_observed": True},
            "conditional",
        ),
    ]
    rows = []
    for name, points, arguments, expected in cases:
        report = surface_geometry(points, **arguments).model_dump(mode="json")
        rows.append({
            "id": name,
            "candidate": report,
            "expected_status": expected,
            "passed": report["inferred"]["status"] == expected,
            "limitation": "Geometry does not prove single-object segmentation; equal-height disconnected objects can satisfy the same priors."
            if name.startswith("same_height")
            else None,
        })
    return rows


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["profile"]].append(row)
    summaries = []
    for profile, group in groups.items():
        summary: dict[str, Any] = {"profile": profile, "samples": len(group)}
        for method in ["h1", "candidate"]:
            errors = [
                r["errors_m"][method]["height_m"]
                for r in group
                if r["errors_m"][method]["height_m"] is not None
            ]
            summary[method] = {
                "height_estimates": len(errors),
                "height_unknown": len(group) - len(errors),
                "height_mae_mm": sum(errors) * 1000 / len(errors) if errors else None,
                "height_max_error_mm": max(errors) * 1000 if errors else None,
            }
        summaries.append(summary)
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--replay",
        type=Path,
        help="Frozen saved camera samples; scorer_only is never input",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checked_h1()
    if args.output.exists():
        raise FileExistsError("Keep prior comparisons; select a fresh output path")
    samples = analytic_samples()
    rows = []
    for origin, dataset in [
        ("analytic", samples),
        (
            "saved",
            json.loads(args.replay.read_text())["samples"] if args.replay else [],
        ),
    ]:
        for sample in dataset:
            rows.append(
                compare(sample, sample["arguments"], origin + "_original_information")
            )
            if "explicit_prior_diagnostic" in sample:
                rows.append(
                    compare(
                        sample,
                        sample["explicit_prior_diagnostic"],
                        origin + "_explicit_priors_separate_diagnostic",
                    )
                )
    source = (
        Path(__file__).resolve().parents[1]
        / "vibe/core/hardware/capabilities/geometry_v2"
    )
    challenges = challenge_checks()
    result = {
        "scope": "offline geometry only; no model calls, new simulations or action-policy tests",
        "model_calls": 0,
        "motions": 0,
        "h1_bundle_sha256": H1_BUNDLE_SHA256,
        "candidate_files": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(source.glob("*.py"))
        },
        "replay_sha256": hashlib.sha256(args.replay.read_bytes()).hexdigest()
        if args.replay
        else None,
        "rows": rows,
        "summary": summarize(rows),
        "challenge_checks": challenges,
        "promotion": "not promoted; less unsupported inference is not proof of better task success or estimation coverage",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result["summary"], indent=2))
    if not all(row["passed"] for row in challenges):
        raise SystemExit("Challenge contract failed; results retained")


if __name__ == "__main__":
    main()
