# General geometry candidate (offline)

`vibe/core/hardware/capabilities/geometry_v2/` contains a pure, typed point-cloud
geometry candidate with explicit assumptions and unknown/inconsistent outputs.
Its [capability contract](../vibe/core/hardware/capabilities/geometry_v2/CAPABILITY.md)
defines sampling checks and limits. Original `h1-v8-v9` remains the active library;
the candidate is not registered as an AST function. No simulator/model/controller
or VibeConfig fields change; Settings Manager and Le Chat schemas are unaffected.

The first change addresses H1's assumption that the smaller horizontal span is
a lower bound on height. That can badly overestimate flat objects. The candidate
reports visible geometry, then only derives full height/base using declared current
vertical height or support-contact priors together with confirmed top visibility.
It never branches on a task, object class or simulator identifier.

## Local use and checks

```python
from vibe.core.hardware.capabilities.geometry_v2 import surface_geometry

report = surface_geometry(points)  # visible samples; full height usually unknown
# Only assert these after independently establishing the conditions:
conditional = surface_geometry(
    points, support_z=measured_support_z,
    top_observed=True, resting_on_support=True,
)
payload = conditional.model_dump(mode="json")
```

The known support plane alone does not justify the second call. Contact derived
from the helper's own output must not be fed back as a supposedly independent prior.

```sh
uv run --no-sync pytest tests/core/hardware/test_surface_geometry.py tests/core/hardware/test_geometry.py -q -n 0
uv run --no-sync python scripts/robo_geometry_audit.py --output /tmp/geometry-comparison.json
# Optional: --replay /path/to/frozen-replay-inputs.json
```

The audit refuses to overwrite prior outputs. Synthetic fixtures cover five
shape families. A replay file has `samples` entries containing `id`, `points`,
`arguments`, `reference_kind` and `scorer_only` height/base references. Optional
`explicit_prior_diagnostic` is a separate, clearly labeled input profile. The
scorer-only fields are read only after both helpers return; no model or simulator
is started. Coverage/unknown rates are separate from error on returned estimates.
Height supplied as a prior and returned unchanged is not independent evidence of
height estimation accuracy. Profiles with different information are not causal A/Bs.

## Initial offline result, 2026-11-29

The 16 saved Lift point clouds (2201–2216) and both saved initial crops from dual
seed 2911 were replayed with their original information. Frozen H1 returned 18
heights; the candidate returned no full height without adequate declared priors.
The two thin-part H1 heights were 105.25 mm and 96.31 mm, versus 20 mm nominal CAD
thickness. Candidate visible-surface statistics remain available, but unsupported
height/base/clearance are null. This is safer uncertainty reporting with reduced
coverage, not an established increase in accuracy or task success.

With identical explicit 20 mm height priors, both algorithms return that height;
the candidate labels the estimate conditional. Analytic fixtures separately check
height derivation from known contact, lifted objects, occluded tops, contradictory
priors, duplicates/lines and background contamination. Same-height mixed objects
remain an explicitly recorded limitation. The candidate stays offline pending a
useful, cross-task runtime evaluation; no default promotion is made from this audit.

Only frozen `h1_v8/` assets are excluded from repository Ruff/Pyright discovery;
the new candidate participates in ordinary source checks. The previous blanket
capability-directory exclusion has been narrowed. Check the offline script too:

```sh
uv run --no-sync ruff check --no-force-exclude vibe/core/hardware/capabilities/geometry_v2
uv run --no-sync ruff format --check --no-force-exclude vibe/core/hardware/capabilities/geometry_v2
uv run --no-sync pyright vibe/core/hardware/capabilities/geometry_v2 tests/core/hardware/test_surface_geometry.py scripts/robo_geometry_audit.py
```

## Runtime clarification, 2026-12-06

The frozen H1 bundle and algorithm remain unchanged. Runtime descriptions now
prefix its historical notes with `h1-runtime-scope-v1`, qualifying arbitrary-shape,
thin-part and partial/mixed-cloud applicability. The version is in the device
manifest, successful policy results and failed-execution evidence. These notes
do not promote geometry-v2 or prove improved success; fresh experiments must
record this description change as part of their protocol.
