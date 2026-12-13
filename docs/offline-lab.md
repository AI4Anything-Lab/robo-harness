# Run and compare robot policies locally

The offline commands use the existing hardware runtime, restricted policy
interpreter and independent simulator verifier. They do not load a model profile,
contact a model service or attach to devices configured via MCP. Installing
dependencies initially requires access to packages. Use the [source setup](getting-started.md)
on Apple Silicon Mac. The old `robo-v0.1.2` release predates these commands.

## First run

```sh
uv run --no-sync robo doctor
uv run --no-sync robo demo --list
uv run --no-sync robo demo stack --open
```

| Scene | Default seed | Task check | Archived code |
|---|---:|---|---|
| `lift` (default) | 911 | `lift_object` | [Point-cloud grasp](demos/lift/policy-1.py.txt) |
| `stack` | 1202 | `stack_objects` | [Grasp](demos/stack/policy-1.py.txt) and [place](demos/stack/policy-2.py.txt) |
| `pickplace` | 1302 | `place_object` | [Can transfer](demos/pickplace/policy-1.py.txt) |

The default run checks the archived source hashes, opens a fresh simulator and
executes those policies in order. It never plays a stored video as a result.
The camera input is RGB-D and H1 is off, matching the original experiments.
Interactive model sessions retain their configured settings.

The runtime acquires a lease and arms the simulator. After successful policy
execution it requests an independent task check, then disarms with an acknowledged
stop, releases the lease and closes the runtime. A motion receipt only measures
the motion. Task success and cleanup have separate evidence. Press Ctrl+C once
to cancel and allow cleanup to finish.

Use `--viewer` for a native simulator window. `--open` opens the finished report.
Change the scene with `--seed N`, or replace the entire saved sequence with
`--policy FILE`. Use only trusted, reviewed policies. They run under Robo's
restricted syntax and can still consume resources or issue simulated actions.
Do not pass these programs to a Python shell. Large first-run downloads and
initial simulator compilation can take time.

## Stack experiment

Why can six moves reach their targets while the task still fails? The archived
model chose absolute coordinates for seed 1202. On a different layout, those
coordinates may point to empty space. The [example policy](../examples/robo/stack-rgbd.py.txt)
estimates both top faces from aligned depth before the gripper obscures them.
It tries up to three descending 3 mm bands, rejects sparse or implausibly sized
patches and checks motion receipts before continuing. It assumes upright cubes,
known vertical offsets and a particular workcell. It is a hand-written example.

In the [side-by-side clip for seed 1203](assets/robo-stack-1203.mp4), watch
the gripper at 4.4 seconds. The two recordings start together at 20 frames per
second in simulation time. Each side holds its final frame when it finishes.
Action labels and line numbers follow the corresponding trace. The closing
verdict comes from each run's independent check.

```sh
uv run --no-sync robo compare stack --candidate examples/robo/stack-rgbd.py.txt \
  --seeds 1202 1203 1204 1205 1206 1207 1208 1209 1210 1211 1212 1213 --open
```

[Download the per-seed summary](assets/stack-comparison.json) for the recorded
hashes, actions, cycles, errors and cleanup. On one Apple Silicon Mac, with
MuJoCo 3.3.7 and Robosuite 1.5.2, all 12 pairs had matching starts. All 24
trials confirmed stop, disarm, release and close.

| Seeds | Baseline | Example | Pair verdict |
|---|---|---|---|
| 1202 | Passed | Passed | Both passed |
| 1203, 1205, 1207, 1208, 1209, 1211 | Failed | Passed | Improvement |
| 1204 | Failed | Descent hit its step limit | Inconclusive |
| 1206, 1210, 1212, 1213 | Motion hit its step limit | Passed | Inconclusive |

Seeds 1202–1207 were development cases. In 1204 the first version declined
to move because four outlying points were above a larger patch. The revised
version found a target, but the descent still stopped after 72 cycles with
13.67 mm maximum axis error. Open the candidate report for that seed to inspect
line 50. Seeds 1208–1213 were checked after that revision, without further
tuning. The full command above returned exit code 1 because it included
inconclusive pairs. These observations describe the listed scenes only.
The results do not measure autonomous model performance or general success rates.

## Compare your own policies

[Download the 1203 replay](assets/stack-1203.zip?raw=true) and open
`stack-1203.html` in a desktop browser. The two recordings start together.
The page opens at the end of the candidate's lift, 4.40 seconds into the
simulation. Choose an action to seek both views to its end time. A shorter
recording holds its last frame. The code icon opens the original policy at
that action. Downloading it saves text and never executes the policy.

Use `--baseline FILE` to compare two trusted local policies. Omitting it
keeps the archived sequence. Both files use Robo's restricted policy syntax.
Here is a small experiment that exposes a trade-off in the Stack workcell.

```sh
uv run --no-sync robo compare stack --baseline examples/robo/stack-rgbd.py.txt \
  --candidate examples/robo/stack-clearance.py.txt --seeds 1204 1217 1224 1225 --open
```

Both examples use the same visible depth samples. When the estimated top
centres differ by less than 60 mm along X and 100 mm along Y, the [clearance
variant](../examples/robo/stack-clearance.py.txt) asks the gripper to close
along X. It sets the orientation on approach and keeps it during transfer.
The thresholds are specific to this workcell. The controller, motion limits
and independent scoring stay fixed.

The [24 pairs](assets/stack-clearance.json) include 12 previously explored
seeds followed by 12 additional seeds with the candidate held fixed.

| Seeds | RGB-D baseline verified | Clearance variant verified |
|---|---:|---:|
| 1202–1213 | 11 of 12 | 12 of 12 |
| 1214–1225 | 10 of 12 | 10 of 12 |

Both passed 20 times. On 1204 and 1224, the baseline motion stopped and
the candidate passed. On 1217 the reverse happened. All three pairs are
inconclusive under the verification rule. Both failed independent verification
on 1225. All 48 runs confirmed cleanup. The four-seed command above returned 1
on this setup. These results give no evidence of a higher pass count on the
new seeds. The variant remains an example.

### First challenge

On seed 1225 the red block reaches the green one. Can you get a stable
stack after release while keeping 1203 working? Start by reproducing the
failure. Change one assumption in a copy, keep the baseline fixed and
declare any extra seeds before running. Do not pass hidden simulator state,
per-seed coordinates or relaxed grading to the policy.

```sh
mkdir -p robo-runs
cp -n examples/robo/stack-clearance.py.txt robo-runs/my-stack.py
# Edit the copy, then record the revision and rerun the same pairs.
git rev-parse HEAD
uv run --no-sync robo compare stack --baseline examples/robo/stack-clearance.py.txt \
  --candidate robo-runs/my-stack.py --seeds 1203 1225 --open
```

<details>
<summary>Worked example and an open problem</summary>

Both runs on 1225 met the release check but only recorded 19 consecutive
stable cycles. The unchanged Stack verifier requires 20. In the copy, change
only the **last** `move_to` after release from `settle_steps=3` to
`settle_steps=5`. Repeating the run produced 21 stable cycles and a pass.
The copy still passed 1203 and 1204. On seed 1217 both versions stopped on
descent, before this change could affect the outcome. Can a different
grasp orientation preserve the 1204 result and recover 1217? Treat all
four seeds as development examples after looking at these results.

</details>

Each seed gets two fresh simulators using the same task and settings. A match
requires equal initial RGB-D and calibration hashes plus joint and gripper
readings. This identifies matching observations, without proving equality of
hidden simulator state. Exact rendering may vary across systems.

- A failed baseline and passing candidate count as `improvement`. The reverse
  counts as `regression`. Equal outcomes give `both_passed` or `both_failed`.
- Different or missing initial readings, a runtime error, missing verification
  or incomplete cleanup make the pair `inconclusive`. Unconfirmed cleanup stops
  further execution. A cancelled baseline leaves the candidate marked as unrun.
- A candidate never replaces a saved policy. Keep new ideas in separate files.
  Declare seeds before testing and include all outcomes when reporting results.

For a negative control, try `printf 'observe()\n' > robo-runs/observe-only.py`
and compare it on Lift 911. Expect a regression and exit code 1.
To inspect rejection before dispatch, run the archived failed attempt.

```sh
uv run --no-sync robo demo pickplace --policy docs/demos/pickplace/rejected-policy.py.txt --open
```

## Files and sharing

By default, `demo` and `compare` create unique directories under `robo-runs/`.
Use `--out NEW_DIR` for a specific new path. Existing output is preserved.
`--json` prints the run or comparison summary on stdout. For comparisons keep
`comparison.html` with its seed directories. It links to both runs per seed.
`comparison.json` checkpoints after each pair.

For an issue or pull request, review `comparison.md`. It contains requested
seeds, recorded outcomes, cleanup, the revision label and policy hashes.
The command uses placeholder names `baseline.py` and `candidate.py` so private
paths stay local. Link to the reviewed source and include the simulator
versions. Record any uncommitted changes separately. The full index links
to `SEED/replay.html` when starting observations match, both recordings
align with the actions, policy hashes match and both runs shut down cleanly.
That single file includes camera frames, XYZ readings and policy source.
Review it before sharing. Individual reports remain available separately.

| Path | Contents |
|---|---|
| `result.json` | Mode, seed, source hashes, dispatched actions, verification and cleanup |
| `verification.json` | Independent verifier checks, when a report was returned |
| `report.html` | Standalone page with embedded policy source and sampled camera frames when available |
| `policies/` and `*.jsonl` | Source, policy steps and hardware events |
| `recordings/` and `evidence/` | Original recording and sensor artifacts when available |
| `simulator.log` | Local diagnostics that may contain absolute paths |

The replay uses simulation time. Clicking an action selects its source line
and seeks when the recording length and control cycles agree. Longer recordings
use sampled previews with extra frames at action boundaries. Keep the MP4 for frame-level inspection. Missing or
ambiguous evidence can disable synchronization, preview or source display.

```sh
uv run --no-sync robo report RUN_DIR --summary-only --out summary.html
uv run --no-sync robo report HARDWARE_RUNS_DIR --run RUN_ID --policies POLICY_DIR --out audit.html
```

Replace placeholders with local paths and the trace filename without `.jsonl`.
An unambiguous trace needs no `--run`. By default the reader looks under
`policies/` and creates a new `report.html`. Existing demo reports need a
different `--out` filename. The reader uses hardware artifacts only. Older
traces can have runtime checks without linked independent evidence. Fallback
stop ACK is shown separately from the main trace.

A summary omits source, camera frames and detailed check descriptions. Review
remaining identifiers, labels, hashes and metrics before sharing. Avoid
publishing raw session logs, local paths, tokens, personal camera data or
unreviewed policies. No report is uploaded automatically.

## Exit codes and diagnostics

| Code | Meaning |
|---|---|
| 0 | Demo verified with clean shutdown, all requested comparisons conclusive with passing candidates, or requested diagnostic/report succeeded |
| 1 | Failed or inconclusive trial, incomplete cleanup, or missing doctor requirement |
| 2 | Usage, prerequisites or file error |
| 130 | Interrupted execution |

`robo doctor --json` checks package discovery and archived hashes. To test the
renderer, run `robo demo lift`. If a simulator fails to start, check the local
diagnostics and [installation guide](getting-started.md). For fresh model
generation use the [interactive workflow](getting-started.md#2-configure-a-vision-model-and-simulator).
