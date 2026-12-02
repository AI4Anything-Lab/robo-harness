# Surface geometry — geometry-v2-candidate1

Offline candidate derived from the limitations of frozen H1 v8/v9. It is **not
registered in the restricted policy interpreter**, not a drop-in replacement for
`resting_geometry`, and not the default library. No arbitrary Python loading is
enabled. Original H1 assets and their checksum remain unchanged.

## Contract

`surface_geometry(points, *, support_z=None, known_height=None,
top_observed=False, resting_on_support=False, tolerance_m=0.003)` returns a typed
`SurfaceGeometryReport`. Use `report.model_dump(mode="json")` for finite JSON.

- Input is 1–128 finite XYZ samples of **one already isolated object**, meters,
  world/robot Z-up, each coordinate within +/-10 m. No camera-frame conversion,
  semantic segmentation, object identity or task labels are inferred.
- `observed` contains exact sample extrema, 3rd/97th percentiles, visible XY spans
  and the median of the upper sample patch. These are visible-sample statistics,
  not full object dimensions, a volume center, hole center or grasp target. Even
  the patch median can lie in empty space for a hollow or concave surface.
- `quality=usable_surface` requires at least 20 unique samples and resolved spread
  along two spatial directions (second centered singular value / sqrt(count) above
  `tolerance_m`). This is a numerical sampling check, **not** semantic purity,
  top visibility, grasp quality or a calibrated confidence probability.
- Duplicates do not add information or reweight statistics. Sparse input returns
  `insufficient`; points/lines and sub-resolution surfaces return `degenerate`.
  In both cases inferred quantities remain null, even with priors.

## Conditional inference

All supplied priors are repeated in `assumptions`; missing conditions and detected
contradictions are returned as stable `issues`. `inferred.status` is `unknown`,
`conditional`, or `inconsistent`. Unknown/inconsistent results have no inferred
height, base or clearance. There is intentionally no `ok`, `grasp`, `elevated`
or task-success flag.

- `top_observed=True` is a **caller assertion** that the object's uppermost surface
  is represented. The function cannot establish that from one partial cloud.
  The 97th Z percentile is then used as a robust approximate top, not a bound.
- `known_height` must be a positive **current world-Z extent** (<=20 m), not an
  unadjusted CAD thickness of an arbitrarily tilted object. With a confirmed top,
  base is approximate top minus this declared height.
- Alternatively, an independently supported `resting_on_support=True` assertion
  with `support_z` allows height to be estimated from top minus the support plane.
  The resulting zero clearance is labeled `assumed_contact_not_measurement`:
  **it cannot independently prove contact or validate a successful placement**.
- `support_z` by itself only declares a lower nonpenetrable horizontal support
  plane under the object. It supplies neither contact nor complete height. A
  lifted object does not become taller just because the plane is known. Do not
  use an arbitrary plane above/intersecting the object as `support_z`.
- A supplied height smaller than the visible vertical range, samples/inferred
  base below the declared support, or height conflicting with declared contact
  cause `inconsistent`, allowing `tolerance_m`. Contact-derived heights no larger
  than the tolerance remain unknown. Values within tolerance are not snapped to
  successful contact. Tolerance is a finite positive resolution <=1 m, not a
  statistical confidence bound or permission to hide discrepancies.

No height is completed from horizontal span. The same code applies across shape
families; no task-, object-, seed- or fixed-workcell-specific branches exist.

## Limits and migration

Conditional validity depends on the caller's assertions. Wrong top/height/contact
priors can remain undetectable. In particular, equal-height multiple objects can
satisfy the same numerical conditions; this is not a clutter-removal algorithm.
No pose orientation, hole geometry, force feedback or grasp planning is added.

Replaying old calls without additional evidence produces unknown full heights.
That loss of coverage is deliberate and must be reported; it is not proof of
improved task success. Independent task scoring must remain separate. Compare
code and notes together, test on new shape/view distributions, then separately
evaluate a restricted runtime integration before any promotion. Preserve H1 as
a named, reproducible baseline rather than silently replacing its behavior.
