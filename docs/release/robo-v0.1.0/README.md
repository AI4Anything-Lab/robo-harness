# Robo v0.1.0 source preview

A developer preview for Apple Silicon Mac, MuJoCo/Robosuite Panda simulation and
the Legacy CLI. Install from this repository; no Robo PyPI/binary package is
published. The inherited distribution version is not the Robo release version.

## What closes this milestone

- One canonical English README and first-run guide, with a separate Robo user
  profile that works before project trust. Model credentials stay in environment.
- Existing robot tasks, code-as-policy execution, H1 and surface measurements,
  trace/recording retention and independent verification, with explicit limits.
- Upstream attribution, contribution and security-reporting paths owned by this
  project; upstream publishing workflows cannot publish this fork by accident.
- Linux CI explicitly provisions and checks software rendering. Ordinary UI
  tests no longer issue unintended live account requests using fake credentials.

## Validation

Mac Python 3.12 regression: **9,905 passed, 18 skipped**. The suite was partitioned
into 9,904 tests plus the fresh-wheel install test (1 passed); the latter used the
same verified dependency cache after the network download was diagnosed. Six
remaining warnings concern upstream pytest/Python deprecations, not unawaited
network coroutines. Pyright, Ruff, formatting and pre-commit passed. GitHub's
[CI workflow](https://github.com/AI4Anything-Lab/robo-harness/actions/workflows/ci.yml)
records the separate Linux release gate; consult the tagged commit's check result.

Fresh environment: independent checkout and new venv, lock-exported hashed
runtime dependencies, simulator extras, actual RGB render and CLI startup. Slow
PyPI downloads required the documented mirror/cache path. This is not a claim
that uncached downloads completed on the local network. No existing venv was copied.

## One autonomous acceptance, Lift 4701

[Original video](lift-4701.mp4) · [Original generated policy](lift-4701-policy.py.txt) ·
[Structured result and hashes](result.json) · [Runtime source hashes](runtime-sha256.json)

![Independent Lift verification](lift-4701-verification.png)

| Measure | Result |
|---|---|
| Protocol | One preselected seed; natural task; no supplied policy; no rerun |
| Model / settings | Provider-reported claude-opus-5-5; temperature 1; thinking off; 128,000 response allowance |
| Observation / capability | RGB-D; H1 v8/v9 on; surface interface available; unchanged controller |
| Independent task verification | Passed, both inside policy and separate verifier |
| Actor lifecycle | Stop ACK, disarm and lease release all confirmed |
| Additional cleanup | Routine post-turn bounded cleanup also ran; not used to infer actor success |
| Wall time / video | 67.4 seconds / 7.8 seconds of simulation |
| Requests / generated policies | 9 / 1 |
| Motion receipts | 3 reached moves; 5 action receipts total |
| H1 use | One resting_geometry call; surface interface not called |
| Input / output tokens | 456,167 / 2,668 |
| Reported cache-read input | 359,769, or 78.87% of input; reported for all 9 responses |
| Cache creation / cost | Creation not reported; no billed cost inferred from tokens |
| Upstream errors / process leaks | None observed / none after exit |

Unattended simulation used explicit `--trust --auto-approve`; the public first-run
instructions use interactive approval. Current continuous execution was retained,
with no new task-wide quotas; fixed structural restrictions and output-completeness
checks remain. This success does not validate new seeds, physical robots, gateway
recovery under failure, or an RSI/surface success-rate improvement. The model used
H1 geometry but did not exercise surface inspection in this run.

## Install and rollback

Follow [getting started](../../getting-started.md). For an exact release, clone
with `git clone --branch robo-v0.1.0 https://github.com/AI4Anything-Lab/robo-harness.git`.
This page preserves the original v0.1.0 acceptance; use the current first-run guide
for the latest source preview. Update by
cloning a new tag in a separate directory and preserving your existing profile.
Rollback uses a separate checkout of the previously accepted commit/tag and its
locked dependencies. Do not reset or clean a working directory containing edits.

## Known boundaries

- Apple Silicon Mac + the Legacy robot path is the supported preview target.
  Linux software rendering is a CI environment, not the Mac Viewer acceptance.
- A compatible vision/tool model account is required. Gateway availability,
  filtering, supported response sizes and billing belong to the provider.
- Examples are selected simulation demonstrations, not a general reliability or
  industrial deployment guarantee. The public acceptance includes selected
  policy/video/result evidence, not private full conversations or credentials.
- H1 is immutable historical geometry. Surface measurements are generic and
  read-only; automatic RSI library maintenance remains future work.
- Python 3.12 is the tested interpreter. Optional Robosuite models/whole-body IK
  are not installed or required for the Panda tasks in this preview.
