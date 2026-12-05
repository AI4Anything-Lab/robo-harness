# Generic read-only surface observation

`inspect_surface` is a manifest-discovered device action for every simulator task
using RGB-D, independently of H1. The simulator setting
`ROBO_SIM_SURFACE_INSPECTION` defaults to `true`. Set it to `false`, restart the
simulator MCP process (device reconnect alone does not reload its environment),
then reconnect and check the Manifest
to remove the action and its description from the Manifest and reject calls at
the adapter boundary. This independent switch leaves RGB-D frame metadata,
perception, H1, controller and verification unchanged; use it for capability
ablations instead of toggling H1. No new Vibe/managed-config schema field is needed. It measures local visible surfaces from a caller's
pixel selection. No task/object identifiers, hidden object poses, contact state,
CAD dimensions, segmentation IDs or workcell-height constants enter the algorithm.
H1's frozen bundle/default and the offline `geometry-v2-candidate1` are unchanged.

Current development comparisons and their limits are summarized in the
[public evidence ledger](release/evidence.md).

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

## Frame access and failure recovery

`robo_observe` wraps the DeviceSnapshot in `result.snapshot`; policy `observe()`
returns the DeviceSnapshot directly. Use `s["sequence"]` for an `inspect_surface`
query, and `s["state"]["perception"]["surface_frame"]` for frame metadata.
There is no `state.surface_frame` alias. The frame description is also in the
Manifest and the model-visible tool descriptions; no image/point-cloud duplication
or simulator truth has been added.

A policy runtime failure requests stop, revokes the current lease and disarms.
Inspect current state/trace, confirm the stop ACK (request stop again if unknown),
acquire a new lease, arm, then reobserve before continuing unfinished work.
Do not reuse the old lease or replay executed actions. Pre-execution AST rejection
alone does not run this stop path; check actual state instead of assuming a stop.
These are existing safety semantics, now documented explicitly.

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
- Optional `region.feedback` and `reference_region.feedback`, version
  `surface-selection-v1`, give the fraction of valid pixels, valid optical-depth
  range in meters, maximum adjacent-pixel depth jump, valid neighbor pair count,
  and the number of those pairs exceeding the reported 10 mm diagnostic threshold.
  Pairs are horizontal/vertical within that box and require both pixels to pass
  the existing depth/world-coordinate filters. Missing pairs/ranges return null;
  no NaN/Infinity enters the receipt. A large jump may reflect an edge, noise or
  a steep surface, not a semantic object boundary. This diagnostic threshold does
  not change plane acceptance tolerances.
- Feedback `next_step` is `review_measured_patch`, `review_subregions`,
  `select_larger_patch` or `reobserve_or_reselect`. Insufficient/degenerate patches
  should not be blindly shrunk. A mixed/nonplanar box is checked in at most four
  deterministic halves (top, bottom, left, right; `four-axis-halves-v1`). Each
  subregion reports only its pixel box, fit status and sampled count using the
  unchanged fitter. No search leaves the caller's box and no recursive splitting
  occurs. Review RGB to decide whether a candidate depicts the intended surface,
  then explicitly query it with the same sequence to obtain its plane. A measured
  candidate can be table/background, a side face, multiple objects or a hole;
  it is not a top-face label, grasp point or task decision. The parent rejection
  and unknown relative height stay unchanged even when a subregion is measurable.
  Older receipts may omit feedback; measurement/provenance fields remain usable.

A centroid can fall in a hole or between disconnected parts. No returned point
is a guaranteed grasp target. Plane fit residual is not a sensor error bound,
calibrated confidence, whole-object height, hidden-bottom clearance or task score.

## Handling an unavailable measurement

`CommandReceipt.status=completed` means the read-only query ran successfully,
not that its patch has a valid plane. Check **both** `status == "measured"` and
`plane != None` before accessing `centroid_xyz`, normals, offsets or using them
in actions. Keep every dependent calculation and action inside the valid branch.
The executable example in `robo_run_policy` is tested through the actual policy
interpreter, including all unavailable statuses and contradictory status/plane
pairs. Reference planes and relative heights require separate checks.

An unresolved measurement is normal data, not a dispatch error. Report its
status/feedback and return control for RGB-based reselection. Keep `plane=null`;
never substitute zero, a cached target or an invented coordinate. A valid query
returning unknown does not stop the device or revoke its lease. Existing stale
frame, command failure and cancellation safety behavior remains unchanged.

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
Quality feedback adds at most four extra bounded fits per rejected mixed region
(query/reference independently), with at most 128 samples per fit. It advances
no physical cycles and does not consume an extra policy action. Actual explicit
requeries still consume ordinary command/action counts. No output-token limits,
motion limits, model settings, H1 bundle or measurement thresholds change.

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

The December 1 CLI recheck established autonomous selection in three fixed
read-only scenes (seven measured regions) with same-frame reuse and actor cleanup.
The December 4 three-task paired smoke kept H1 on in both groups: five of six
trials passed; Stack with surfaces ended on an upstream stream interruption.
Four surface queries produced one measured target plane; these data do not show
an operation-success benefit. Selection feedback was added after replaying the
same saved RGB-D: three rejected boxes crossed depth edges, and deterministic
halves exposed measurable patches without changing parent outcomes. Replay is
diagnostic evidence, not autonomous task success or semantic region validation.
These development cases do not establish exhaustive clutter/occlusion robustness
or improved manipulation success. There are no new VibeConfig/Settings Manager/Le Chat
fields and no changed controller, AST restrictions, verifier or H1 default.

The 2026-11-30 acceptance used three fixed analyst-selected boxes through the real
stdio MCP + restricted policy path (no model calls): table/reference returned zero,
a small flat visible patch returned 19.967 mm relative to the continued table,
and the full part crop returned `mixed_or_nonplanar`/null. All three retained the
same physical state. The final scoped suite passed 24 tests; the broader hardware,
simulator and Robo tool suite passed 267 before the final disconnect-race guard,
which the final scoped suite covers. These counts overlap, and neither is a task
success count. Restart an existing simulator MCP connection to discover the action.
