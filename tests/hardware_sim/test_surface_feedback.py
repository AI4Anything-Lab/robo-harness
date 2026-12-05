from __future__ import annotations

import numpy as np
import pytest

from vibe.hardware_sim._surface import frame_evidence, inspect_frame
from vibe.hardware_sim.models import SurfaceInspectParameters, SurfaceRegionSamples


def inspect(depth, box=None, reference=None):
    height, width = depth.shape
    intrinsic = np.array([[100.0, 0, width / 2], [0, 100.0, height / 2], [0, 0, 1]])
    pose = np.eye(4)
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    source = frame_evidence(
        rgb=rgb,
        depth=depth,
        intrinsics=intrinsic,
        pose=pose,
        epoch="fixture",
        camera="camera",
        sequence=3,
        simulation_time_s=0.0,
        control_cycles_used=0,
        reported_at="2026-12-04T00:00:00Z",
        rgbd_uri=None,
    )
    return inspect_frame(
        (depth, intrinsic, pose),
        source,
        SurfaceInspectParameters(
            bbox_xyxy=box or (0, 0, width, height),
            sequence=3,
            reference_bbox_xyxy=reference,
        ),
    )


def test_mixed_depth_feedback_preserves_rejection_and_offers_bounded_pixel_regions():
    depth = np.ones((24, 24))
    depth[12:] = 1.2
    before = depth.copy()
    report = inspect(depth)
    assert report.measurement.surface.status == "mixed_or_nonplanar"
    assert report.measurement.surface.plane is None
    feedback = report.region.feedback
    assert feedback is not None
    assert feedback.valid_pixel_fraction == 1
    assert feedback.max_neighbor_depth_jump_m == pytest.approx(0.2)
    assert feedback.depth_jump_pairs == 24
    assert feedback.next_step == "review_subregions"
    assert len(feedback.subregions) == 4
    assert [r.status for r in feedback.subregions[:2]] == ["measured", "measured"]
    for child in feedback.subregions:
        x0, y0, x1, y1 = child.bbox_xyxy
        assert 0 <= x0 < x1 <= 24 and 0 <= y0 < y1 <= 24
        assert (
            inspect(depth, child.bbox_xyxy).measurement.surface.status == child.status
        )
    assert report.measurement.support_contact == "unknown"
    assert report.measurement.single_object == "unverified"
    assert np.array_equal(before, depth)
    assert report.model_dump() == inspect(depth).model_dump()


def test_smooth_sloped_surface_is_not_mislabeled_from_total_depth_range():
    x = np.arange(24)[None, :]
    depth = np.broadcast_to(1 / (1 - 0.25 * (x - 12) / 100), (24, 24)).copy()
    report = inspect(depth)
    feedback = report.region.feedback
    assert report.measurement.surface.status == "measured"
    assert feedback is not None
    assert feedback.depth_range_m is not None
    assert feedback.depth_range_m[1] - feedback.depth_range_m[0] > 0.05
    assert feedback.depth_jump_pairs == 0
    assert feedback.subregions == ()
    assert feedback.next_step == "review_measured_patch"


@pytest.mark.parametrize("invalid", [0, np.nan, np.inf, 6.0])
def test_missing_depth_returns_finite_feedback_and_no_fabricated_candidate(invalid):
    report = inspect(np.full((24, 24), invalid))
    feedback = report.region.feedback
    assert report.measurement.surface.status == "insufficient"
    assert feedback is not None
    assert feedback.valid_pixel_fraction == 0
    assert feedback.depth_range_m is None
    assert feedback.max_neighbor_depth_jump_m is None
    assert feedback.neighbor_pairs == 0
    assert feedback.subregions == ()
    assert feedback.next_step == "reobserve_or_reselect"
    report.model_dump_json()


def test_too_small_and_thin_selections_do_not_advise_blind_shrinking():
    tiny = inspect(np.ones((2, 2)))
    line = inspect(np.ones((1, 24)))
    assert tiny.measurement.surface.status == "insufficient"
    assert line.measurement.surface.status == "degenerate"
    for r in [tiny, line]:
        assert r.region.feedback is not None
        assert r.region.feedback.next_step == "select_larger_patch"
        assert r.region.feedback.subregions == ()


def test_reference_has_independent_feedback_and_cannot_rescue_query_height():
    depth = np.ones((24, 48))
    depth[12:, :24] = 1.2
    report = inspect(depth, (0, 0, 24, 24), (24, 0, 48, 24))
    assert report.region.feedback is not None
    assert report.reference_region is not None
    assert report.reference_region.feedback is not None
    assert report.region.feedback.depth_jump_pairs == 24
    assert report.reference_region.feedback.depth_jump_pairs == 0
    assert report.reference_region.feedback.next_step == "review_measured_patch"
    assert report.measurement.relative_height_m is None
    assert report.measurement.relative_height_reason == "surface_unmeasured"


def test_old_region_receipt_without_feedback_remains_readable():
    old = SurfaceRegionSamples.model_validate({
        "bbox_xyxy": [0, 0, 10, 10],
        "pixel_count": 100,
        "valid_pixel_count": 100,
        "sampled_count": 100,
    })
    assert old.feedback is None
