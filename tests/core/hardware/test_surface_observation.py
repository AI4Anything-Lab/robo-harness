from __future__ import annotations

import pytest

from vibe.core.hardware.surface_observation import measure_surface


def plane_points(z=0.84):
    return [[x / 100, y / 100, z] for x in range(-5, 6) for y in range(-5, 6)]


def test_local_plane_and_relative_height_do_not_claim_contact_or_object_height():
    report = measure_surface(plane_points(), reference_points=plane_points(0.82))
    assert report.surface.status == "measured"
    assert report.surface.plane is not None
    assert report.surface.plane.normal_xyz == pytest.approx([0, 0, 1])
    assert report.surface.plane.offset_m == pytest.approx(-0.84)
    assert report.relative_height_m == pytest.approx(0.02)
    assert report.relative_height_reason == "conditional_reference_extension"
    assert report.reference_plane_continuation_assumed
    assert report.complete_top == "unknown"
    assert report.support_contact == "unknown"
    assert "object_height" not in report.model_dump()


def test_dominant_patch_tolerates_sparse_outliers_but_rejects_mixed_surfaces():
    points = plane_points()
    points[-8:] = [[x, y, z + 0.08] for x, y, z in points[-8:]]
    patch = measure_surface(points).surface
    assert patch.status == "measured"
    assert patch.plane is not None
    assert patch.plane.offset_m == pytest.approx(-0.84)
    assert patch.plane.inliers == 113
    mixed = plane_points()
    mixed[60:] = [[x, y, z + 0.08] for x, y, z in mixed[60:]]
    result = measure_surface(mixed, reference_points=plane_points(0.82))
    assert result.surface.status == "mixed_or_nonplanar"
    assert result.relative_height_m is None


@pytest.mark.parametrize(
    "shape", ["rectangle", "disk", "annulus", "sloped", "vertical"]
)
def test_generic_surface_directions_and_unknown_contact_across_shapes(shape):
    points = plane_points()
    if shape == "rectangle":
        points = [[2 * x, y, z] for x, y, z in points]
    elif shape in {"disk", "annulus"}:
        points = [p for p in points if p[0] ** 2 + p[1] ** 2 <= 0.0025]
        if shape == "annulus":
            points = [p for p in points if p[0] ** 2 + p[1] ** 2 >= 0.0009]
    elif shape == "sloped":
        points = [[x, y, z + x * 0.5] for x, y, z in points]
    elif shape == "vertical":
        points = [[0.3, y, z + x] for x, y, z in points]
    result = measure_surface(points)
    assert result.surface.plane is not None
    assert result.surface.plane.residual_max_m < 1e-8
    expected = (
        [-0.4472135955, 0, 0.894427191]
        if shape == "sloped"
        else [1, 0, 0]
        if shape == "vertical"
        else [0, 0, 1]
    )
    assert result.surface.plane.normal_xyz == pytest.approx(expected, abs=1e-7)
    assert result.relative_height_m is None
    assert result.single_object == "unverified"
    assert result.complete_top == result.support_contact == "unknown"


def test_reference_offset_is_evaluated_at_query_and_vertical_reference_is_unknown():
    # Reference plane rises 0.1 m per X meter. Query centered at x=0.5, z=0.94;
    # extended reference there is z=0.87, giving 0.07 (not median-Z difference).
    reference = [[x, y, z + x * 0.1] for x, y, z in plane_points(0.82)]
    points = [[x + 0.5, y, z] for x, y, z in plane_points(0.94)]
    assert measure_surface(
        points, reference_points=reference
    ).relative_height_m == pytest.approx(0.07)
    vertical = [[0.3, y, x] for x, y, _ in plane_points()]
    result = measure_surface(points, reference_points=vertical)
    assert result.relative_height_m is None
    assert result.relative_height_reason == "reference_not_horizontal"


@pytest.mark.parametrize(
    "points,reason",
    [
        ([], "insufficient"),
        ([[0, 0, 1]] * 128, "insufficient"),
        ([[x / 100, 0, 1] for x in range(20)], "degenerate"),
    ],
)
def test_unresolved_samples_and_reference_do_not_manufacture_a_height(points, reason):
    assert measure_surface(points).surface.status == reason
    result = measure_surface(plane_points(), reference_points=points)
    assert result.relative_height_m is None
    assert result.relative_height_reason == "reference_unmeasured"


@pytest.mark.parametrize(
    "points",
    [
        [[0, 0, True]],
        [[0, 0, float("nan")]],
        [[0, 0, float("inf")]],
        [[0, 0, 10**1000]],
        [[0, 0]],
        [[0, 0, 1]] * 129,
    ],
)
def test_invalid_geometry_is_rejected_before_computation(points):
    with pytest.raises(ValueError):
        measure_surface(points)


def test_coplanar_mixed_objects_remain_explicitly_unverified():
    points = plane_points()
    points = [
        [x + (-0.5 if i < 60 else 0.5), y, z] for i, (x, y, z) in enumerate(points)
    ]
    result = measure_surface(points, reference_points=plane_points(0.82))
    assert result.surface.status == "measured"
    assert result.single_object == "unverified"
    assert result.support_contact == result.complete_top == "unknown"
