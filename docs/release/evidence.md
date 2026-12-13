# Evidence ledger

This page separates selected demonstrations, engineering tests and comparative
experiments. It is not a leaderboard, a guarantee of success on new seeds, or
physical-robot validation.

## Stack100 and the 3D lab

The [Stack100 study](../stack100.md) records 700 local simulations with fixed
hand-written policies. On 2000–2099, a change to jaw direction and settling
time raised the number of passes from 78 to 99. Seven of the earlier motions
stopped before the verifier ran. The [lower-release experiment](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both)
was developed on the remaining failure, 2025. On the next 100 layouts, the
two final policies tied at 100 passes each. The lower release cost 0.83
additional cycles on average. The [per-seed data](../assets/stack100.json)
includes the intermediate policies and early stops.

The [browser lab](https://ai4anything-lab.github.io/robo-showcase/lab/#mode=both)
contains five selected paired replays with recorded poses, policy source
and camera samples. Only the simulator grades runs. The extra visual
geometry is for playback after shutdown.

## Local policy comparison

The [second experiment](../offline-lab.md#compare-your-own-policies) compares
two hand-written RGB-D policies. The clearance variant passed 22 of 24
individual trials and the baseline passed 21. On the 12 additional seeds
both passed 10. Twenty pairs passed on both sides, one failed on both and
three had an unverified motion failure on one side. See [all outcomes](../assets/stack-clearance.json).

The [Stack experiment](../offline-lab.md#stack-experiment) compares two saved
model-written programs against a hand-written RGB-D example. Twelve paired
seeds yielded one shared pass, six baseline failures with passing candidates
and five inconclusive pairs. [Per-seed data](../assets/stack-comparison.json)
includes the unresolved descent and the policy hashes. No new model calls or
physical hardware were involved.

## Patch acceptance, 2026-12-06

[v0.1.2 Lift 4701](robo-v0.1.2/README.md): one natural-language CLI trial,
11 requests, 72.2 s, independent verification and actor stop ACK/disarm/release.
The first policy was rejected before action and is published alongside the
successful policy and original video. Existing installation acceptance; a
separate fresh environment passed installation/render/connection checks.
This is a lifecycle and feedback regression, not a success-rate improvement.

## Source-preview acceptance, 2026-12-05

[Fresh-environment Lift 4701](robo-v0.1.0/README.md): one fixed autonomous CLI run,
9 model requests, 67.4 s, independent verification and actor ACK/disarm/release.
The original video and policy are published. This is a packaging/lifecycle check,
not a new success-rate estimate or proof of surface-interface benefit.

## Selected demonstrations

| Record | Model as reported | Task result / actor cleanup | Public evidence |
|---|---|---|---|
| Lift 911, 2026-11-19 | claude-fable-5 | Passed / ACK and lease release | [Original video, policy, hashes](../demos/README.md) |
| Stack 1202, 2026-11-21 | claude-opus-5-5 | Passed / ACK and lease release | [Original video, policy, hashes](../demos/README.md) |
| PickPlaceCan 1302, 2026-11-21 | claude-opus-5-5 | Passed / ACK and lease release | [Original video, policy, hashes](../demos/README.md) |
| Ordered four-object sorting, 2026-11-27 | Opus 5.5 | 4/4 / complete | [Gallery evidence](https://github.com/AI4Anything-Lab/robo-showcase/blob/main/README.md) |
| Big Item First, 2026-11-27 | Opus 5.5 | 4/4 / **fallback**, final content filter | [Gallery evidence](https://github.com/AI4Anything-Lab/robo-showcase/blob/main/README.md) |
| Change of Plan, 2026-11-27 | Opus 5.5 | 4/4 / complete, operator changed instructions | [Gallery evidence](https://github.com/AI4Anything-Lab/robo-showcase/blob/main/README.md) |
| Dual-nut assembly 2911 | Opus 5.5 | Both independently passed / complete | [Video and original policies](https://ai4anything-lab.github.io/robo-showcase/) |

The gallery also contains pause/resume and single-nut journeys. These are
different protocols and dates, not a paired success-rate comparison. The first
three records used H1 off; later gallery records have per-run H1 metadata.
Historical versions and dirty-source hashes are preserved in
[source-versions.json](../demos/source-versions.json). Some full conversations are
private local artifacts; the public packages contain selected policies, videos,
hashes and verification summaries, not all original session logs.

## Generic surface measurements: development evidence

All rows below concern the generic read-only interface, not a new task-specific
grasp controller. H1, AST restrictions, control and independent scoring were kept
separate from the interface changes.

| Date / protocol | Observation | What it establishes |
|---|---|---|
| 2026-12-01, three fixed read-only scenes | Autonomous region selection; seven measured regions | Selection and same-frame query path worked in these scenes |
| 2026-12-04, surface on/off, three task pairs; H1 on both sides | 5/6 total successes; one surface-on Stack interrupted upstream | Integration smoke; no established task-success benefit |
| 2026-12-04, feedback old/new, six pairs | Old 5/6, new 6/6; sole outcome difference involved upstream stream interruption | Does **not** isolate a causal success-rate improvement |
| 2026-12-05, frame/lease contract recheck | Stack 4403 and 4404 completed; second recovered after null dereference | Two engineering regressions checked, not new held-out success estimates |
| 2026-12-05, explicit measurement-validity contract | Stack 4404 passed; 12 model calls, 279.1 s, 6/6 moves reached; actor ACK/disarm/release | Generated guards used, but all three queried planes were measured |
| Same validity change, replay + scoped tests | Original rejected plane stayed null; guarded branch did not issue dependent motion; 189 related tests passed | Unavailable-plane branch verified offline, not triggered in that live trial |

The latest live run also retained one rejected attribute-method policy call
before autonomous correction. No failure was erased. Null remains a valid
unavailable-measurement result; query completion is not geometry validity.

These are summaries of local development records, not new runs performed by
publishing this page. Raw private reports are not linked as public artifacts.
See the [surface contract](../robo-surface-observation.md) for executable tests.
Release acceptance should add its own exact version and public result separately.

## H1 and RSI boundaries

H1 v8/v9 is an immutable historical geometry package. Prior cube-lifting results
were 18/30 → 30/30 (v8) and 15/30 → 29/30 (independent v9 seeds).
Those experiments used a different harness and protocol; they are not current
Mac CLI success rates. Stack/restack did not establish the same broad benefit.

The offline geometry-v2 candidate is not a default policy capability. Automated
library maintenance, cross-task promotion and rollback remain future work.
No surface-interface result above proves a general RSI improvement.

## How to read success

- A reached move is control convergence, not task completion.
- Task success requires independent verification, including release/stability
  where the task contract requires them.
- Autonomous lifecycle success additionally requires actor-initiated stop ACK
  and lease release. Fallback cleanup is separately reported.
- Video duration omits model waits; use wall-clock duration for latency.
- Cache-read tokens are a subset of input tokens. Missing cache fields are
  unknown, not a measured zero. Tokens alone do not determine billed cost.
