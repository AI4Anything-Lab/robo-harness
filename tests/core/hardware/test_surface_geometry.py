from __future__ import annotations

import json
import math

import pytest

from vibe.core.hardware.capabilities.geometry_v2 import surface_geometry


def top_patch(z=0.84):
    return [[x / 100, y / 100, z] for x in range(-5, 6) for y in range(-5, 6)]


def test_visible_patch_and_support_do_not_determine_complete_height():
    result = surface_geometry(top_patch(), support_z=0.82)
    assert result.quality == "usable_surface"
    assert result.observed.z_p97_m == pytest.approx(0.84)
    assert result.inferred.status == "unknown"
    assert result.inferred.height_m is None
    assert result.inferred.base_z_m is None
    assert result.inferred.clearance_m is None
    assert "top_not_confirmed" in result.issues


def test_current_vertical_height_and_confirmed_top_give_conditional_base():
    result = surface_geometry(
        top_patch(0.96), support_z=0.82, known_height=0.02, top_observed=True
    )
    assert result.inferred.status == "conditional"
    assert result.inferred.height_m == pytest.approx(0.02)
    assert result.inferred.base_z_m == pytest.approx(0.94)
    assert result.inferred.clearance_m == pytest.approx(0.12)
    assert result.inferred.sources["height_m"] == "known_vertical_height_prior"
    assert result.assumptions.top_observed
    # The identical view could be a much taller object; no implicit contact.
    unknown = surface_geometry(top_patch(0.96), support_z=0.82, top_observed=True)
    assert unknown.inferred.status == "unknown"
    assert unknown.inferred.height_m is None


def test_explicit_contact_is_a_prior_and_conflicting_priors_are_rejected():
    contact = surface_geometry(
        top_patch(), support_z=0.82, top_observed=True, resting_on_support=True
    )
    assert contact.inferred.height_m == pytest.approx(0.02)
    assert contact.inferred.base_z_m == pytest.approx(0.82)
    assert contact.inferred.sources["clearance_m"] == "assumed_contact_not_measurement"
    assert contact.inferred.status == "conditional"
    conflict = surface_geometry(
        top_patch(0.96),
        support_z=0.82,
        known_height=0.02,
        top_observed=True,
        resting_on_support=True,
    )
    assert conflict.inferred.status == "inconsistent"
    assert conflict.inferred.base_z_m is None
    assert "contact_prior_conflicts_with_height" in conflict.issues


def test_visible_extent_and_support_can_falsify_height_prior():
    side = [[0.0, y / 100, 0.82 + z / 100] for y in range(5) for z in range(5)]
    report = surface_geometry(side, known_height=0.02, top_observed=True)
    assert report.inferred.status == "inconsistent"
    assert "visible_extent_exceeds_height_prior" in report.issues
    below = surface_geometry(
        top_patch(), known_height=0.1, top_observed=True, support_z=0.82
    )
    assert below.inferred.status == "inconsistent"
    assert "inferred_base_below_support" in below.issues


@pytest.mark.parametrize(
    ("cloud", "quality"),
    [
        ([[0.0, 0.0, 0.84]] * 128, "degenerate"),
        ([[i / 100, 0.0, 0.84] for i in range(30)], "degenerate"),
        (top_patch()[:19], "insufficient"),
        (
            [[x / 100000, y / 100000, 0.84] for x in range(5) for y in range(5)],
            "degenerate",
        ),
    ],
)
def test_sampling_count_cannot_hide_unresolved_surface(cloud, quality):
    report = surface_geometry(cloud, known_height=0.02, top_observed=True)
    assert report.quality == quality
    assert report.inferred.status == "unknown"
    assert report.inferred.base_z_m is None
    json.dumps(report.model_dump(mode="json"), allow_nan=False)


@pytest.mark.parametrize(
    "cloud",
    [
        [],
        [[0, 0, 0.84]] * 129,
        [[False, 0, 0.84]],
        [[0, 0, float("nan")]],
        [[0, 0, float("inf")]],
        [[0, 0, 840]],
        [[0, "0", 0.84]],
        [[0, 0]],
        [[0, 0, 0, 0]],
    ],
)
def test_rejects_malformed_or_out_of_bounds_points(cloud):
    with pytest.raises(ValueError):
        surface_geometry(cloud)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"known_height": 0},
        {"known_height": -0.02},
        {"known_height": True},
        {"known_height": float("inf")},
        {"support_z": float("nan")},
        {"support_z": 820},
        {"top_observed": "true"},
        {"resting_on_support": 1},
        {"resting_on_support": True},
        {"tolerance_m": 0},
        {"tolerance_m": float("nan")},
    ],
)
def test_rejects_invalid_priors_and_resolution(kwargs):
    with pytest.raises(ValueError):
        surface_geometry(top_patch(), **kwargs)


def test_contact_prior_cannot_hide_samples_below_declared_support():
    cloud = top_patch()[:100] + [[i / 100, 0.0, 0.79] for i in range(20)]
    result = surface_geometry(
        cloud, support_z=0.82, top_observed=True, resting_on_support=True
    )
    assert result.inferred.status == "inconsistent"
    assert result.inferred.height_m is None
    assert "visible_points_below_support" in result.issues


@pytest.fixture(params=["box", "bar", "plate", "cylinder", "ring"])
def shape(request):
    # Analytic top-surface fixtures. Labels/dimensions never enter library code.
    name = request.param
    height = {
        "box": 0.04,
        "bar": 0.025,
        "plate": 0.006,
        "cylinder": 0.06,
        "ring": 0.02,
    }[name]
    if name in {"cylinder", "ring"}:
        radii = [0.01, 0.02, 0.03] if name == "cylinder" else [0.035, 0.045, 0.055]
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
        width, depth = {"box": (0.04, 0.04), "bar": (0.16, 0.03), "plate": (0.14, 0.1)}[
            name
        ]
        cloud = [
            [width * x / 10, depth * y / 10, 0.82 + height]
            for x in range(-5, 6)
            for y in range(-5, 6)
        ]
    return cloud, height


def test_shape_families_need_explicit_priors_and_do_not_produce_grasps(shape):
    cloud, height = shape
    unconfirmed = surface_geometry(cloud, known_height=height)
    assert unconfirmed.inferred.status == "unknown"
    missing_height = surface_geometry(cloud, support_z=0.82, top_observed=True)
    assert missing_height.inferred.status == "unknown"
    conditional = surface_geometry(
        cloud, support_z=0.82, known_height=height, top_observed=True
    )
    assert conditional.quality == "usable_surface"
    assert conditional.inferred.base_z_m == pytest.approx(0.82)
    contact = surface_geometry(
        cloud, support_z=0.82, top_observed=True, resting_on_support=True
    )
    assert contact.inferred.height_m == pytest.approx(height)
    assert (
        not {"grasp", "center", "elevated", "ok", "task_success"}
        & conditional.model_dump().keys()
    )


def test_yaw_translation_and_sampling_order_preserve_vertical_inference(shape):
    cloud, height = shape
    yaw = 0.73
    moved = [
        [
            math.cos(yaw) * x - math.sin(yaw) * y + 0.3,
            math.sin(yaw) * x + math.cos(yaw) * y - 0.2,
            z + 0.12,
        ]
        for x, y, z in cloud
    ]
    # Plane remains at .82: clearance must not disappear after lifting.
    result = surface_geometry(
        moved, support_z=0.82, known_height=height, top_observed=True
    )
    assert result.inferred.base_z_m == pytest.approx(0.94)
    assert result.inferred.clearance_m == pytest.approx(0.12)
    reordered = surface_geometry(
        list(reversed(moved)), support_z=0.82, known_height=height, top_observed=True
    )
    assert reordered == result


def test_duplicates_do_not_reweight_surface_estimates():
    cloud = top_patch()
    original = surface_geometry(cloud, known_height=0.02, top_observed=True)
    duplicated = surface_geometry(
        cloud + cloud[:7], known_height=0.02, top_observed=True
    )
    assert duplicated.observed.count == 128
    assert duplicated.observed.unique_count == 121
    assert duplicated.inferred == original.inferred
    assert (
        duplicated.observed.upper_patch_median_xyz_m
        == original.observed.upper_patch_median_xyz_m
    )


def test_missing_information_is_reported_together():
    report = surface_geometry(top_patch(), support_z=0.82)
    assert {"top_not_confirmed", "height_not_identifiable"} <= set(report.issues)


def test_huge_integer_is_rejected_before_float_conversion():
    with pytest.raises(ValueError, match="finite metric"):
        surface_geometry([[0, 0, 10**1000]])


def test_resolved_side_surface_with_known_height_still_needs_top_evidence():
    side = [[0.0, y / 100, 0.82 + z * 0.003] for y in range(-5, 6) for z in range(1, 6)]
    result = surface_geometry(side, known_height=0.02)
    assert result.quality == "usable_surface"
    assert result.inferred.status == "unknown"
    assert "top_not_confirmed" in result.issues
