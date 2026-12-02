# Generic read-only surface observation

`inspect_surface` is a manifest-discovered device action for every simulator task
using RGB-D, independently of H1. It measures local visible surfaces from a caller's
pixel selection. No task/object identifiers, hidden object poses, contact state,
CAD dimensions, segmentation IDs or workcell-height constants enter the algorithm.
H1's frozen bundle/default and the offline `geometry-v2-candidate1` are unchanged.

## Calling from a policy

View the current `robo_observe` RGB image and select a small, visibly flat patch.
Use `inspect_surface(bbox_xyxy=[left, top, right, bottom], sequence=s["sequence"])`;
`s` is the current snapshot from `observe()`. An optional
`reference_bbox_xyxy=[left, top, right, bottom]` selects a reference patch in the
**same frame**. Pixel origin is top-left; right/bottom are exclusive. Image bounds
come from `state.perception.surface_frame.image_size_wh` (384 or 512 currently).
Boxes are ephemeral selections, not persistent tracked objects. Consecutive
`inspect_surface` calls preserve snapshot.sequence and the cached RGB-D evidence,
so reuse the observed sequence for multiple regions, within or across policies.
An intervening observe() returns the same sequence and source evidence. Reobserve
after any other command or device state change; this does not change the legacy
`inspect_region` or motion-command sequence semantics.

The returned command receipt uses the existing contract:

```python
# After inspecting the current RGB image, supply your own pixel selections.
# query_box / reference_box are image selections, not CAD or world coordinates.
s = observe()
r = inspect_surface(
    bbox_xyxy=query_box,
    reference_bbox_xyxy=reference_box,
    sequence=s["sequence"],
)
surface = r["result"]["surface"]
measurement = surface["measurement"]
print(measurement["surface"]["status"])
print(measurement["relative_height_m"])
print(surface["source"])
```

`query_box` and `reference_box` above are placeholders for pixel boxes selected
from RGB, not pre-existing policy variables. The direct call and
`act("inspect_surface", ...)` have identical receipt shapes. NumPy computation
runs outside the restricted policy interpreter; no import/file/eval capability is
added to policies. The new action is advertised only for RGB-D connections.

## Output contract

- `measurement.surface.status`: `measured`, `insufficient`, `degenerate` or
  `mixed_or_nonplanar`. Only `measured` carries a `plane`.
- `plane`: unit `normal_xyz`, `offset_m` for `n dot p + d = 0`, sampled-inlier
  `centroid_xyz`, inlier count/fraction, RMS/max residual, second tangent RMS
  spread. Normal sign is positive Z; for vertical planes, the largest component
  is positive. This is a convention, not an object's outward normal.
- Optional `measurement.reference`: the same patch contract. Reference must be
  within 15 degrees of horizontal for a relative vertical offset.
- `relative_height_m`: at the query's sampled-inlier centroid, its Z minus the
  continued reference plane's Z at that XY. `relative_at_xyz` identifies the
  evaluation location. It may be negative. Missing/unusable reference or query
  gives null with a specific `relative_height_reason`.
- A returned offset has reason `conditional_reference_extension` and
  `reference_plane_continuation_assumed=true`. The reference patch may be far
  away or belong to another object; the interface does not establish support
  association or validity of extrapolation.
- `complete_top` and `support_contact` remain `unknown`; `single_object` is
  `unverified`. These fields cannot become the geometry-v2 caller assertions.

A centroid can fall in a hole or between disconnected parts. No returned point
is a guaranteed grasp target. Plane fit residual is not a sensor error bound,
calibrated confidence, whole-object height, hidden-bottom clearance or task score.

## Sampling and provenance

`region` and `reference_region` record each caller box, total/valid pixel counts,
sample count and `unfiltered-metric-roi-v1` preprocessing version. Unproject
aligned optical-Z meters using K and camera-to-world into world Z-up. Filter only
finite 0.05–5 m depth and finite +/-10 m coordinates; keep all colors and retain
the table. Sample at most 128 points evenly in row-major order per region.
This is not semantic segmentation; a small part can be missed by sampling.

The `local-surface-v1` fitter requires 12 unique samples, at least 3 mm second
tangent RMS spread, max orthogonal residual 1.5 mm, and 80% sample support for a
dominant plane. It fits arbitrary orientations; at most 256 deterministic random
hypotheses handle sparse outliers. These are fixed local computation bounds and
engineering tolerances, not new model/task token/time/action quotas. Coplanar
multiple objects and holes can pass. Nonplanar curved surfaces may return unknown.

`source` records sequence, physical `simulation_time_s`, `control_cycles_used`,
camera and image size, metric-depth convention, intrinsic/extrinsic calibration,
calibration/RGB-D hashes, frame ID and raw `rgbd_uri` when evidence storage is
enabled. Hashes include array shape/dtype/content. Frame ID also includes reset
epoch and physical time. The same physical frame retains its ID across metadata-only
state changes; surface queries now preserve both the frame and sequence. `reported_at` is metadata-report wall time, **not sensor exposure
time**. A new sequence or wall timestamp alone does not prove physical advancement.

Queries use the usual lease/arm guard and counted command channel, but advance
neither snapshot.sequence nor simulation cycles. Unique command IDs, receipts and
policy action counts still record every query; they do not reset any budget.
Reobserve after other commands or device state changes;
stale/out-of-bounds/malformed selections return a failed receipt, and policy
execution aborts before later actions. Cancellation discards the query; any
already scheduled bounded CPU calculation may finish on its detached copied frame
and cannot access or move the device. Safety stop/ACK/release retain their existing
semantics (stop's own cleanup step is separate from read-only measurement).

## Validation and current limits

Tests cover plane direction, five shape families, relative height on a sloped
reference, vertical reference rejection, duplicates/lines/invalid data, mixed
depths and explicit coplanar-mixing limitations. Native runtime/policy tests read
the table without motion and retain identical physical frame identity. A stdio
MCP test checks transmission and invalidation after actual physics advances.

```sh
uv run --no-sync pytest tests/core/hardware/test_surface_observation.py tests/hardware_sim/test_surface_inspection.py -q -n 0
```

This establishes API behavior, not autonomous model ROI selection or improved task
success. Model selection of regions under clutter/occlusion is the next separate
gate before task comparisons. There are no new VibeConfig/Settings Manager/Le Chat
fields and no changed controller, AST restrictions, verifier or H1 default.

The 2026-11-30 acceptance used three fixed analyst-selected boxes through the real
stdio MCP + restricted policy path (no model calls): table/reference returned zero,
a small flat visible patch returned 19.967 mm relative to the continued table,
and the full part crop returned `mixed_or_nonplanar`/null. All three retained the
same physical state. The final scoped suite passed 24 tests; the broader hardware,
simulator and Robo tool suite passed 267 before the final disconnect-race guard,
which the final scoped suite covers. These counts overlap, and neither is a task
success count. Restart an existing simulator MCP connection to discover the action.
