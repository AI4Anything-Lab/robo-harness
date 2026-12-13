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

## Run a suite

Start with the [offline dashboard](assets/robo-variation.zip?raw=true).
Unzip it, open `robo-variation.html` and select **Failed**. On Stack 1203
the final image shows the two cubes still on the table. Select 1202 to
see the successful stack. The samples show the order of events. For timing
and source lines, open an episode report from your own local run.

```sh
uv run --no-sync robo bench --list
uv run --no-sync robo bench smoke --no-video --out robo-runs/check
uv run --no-sync robo bench variation --open
uv run --no-sync robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

| Suite | Fixed scenes and seeds | Purpose |
|---|---|---|
| `smoke` (default) | Lift 911, Stack 1202, PickPlace 1302 | Check all three archived setups |
| `variation` | Lift 911–913, Stack 1202–1204, PickPlace 1302–1304 | Test each sequence on two nearby seeds |
| `stack` | Stack 1202, 1203, 1204, 1217, 1225 | Revisit known grasp and settling cases |

Each episode gets a fresh simulator. `--policy SCENE=FILE` replaces the
entire archived sequence for that scene. Repeat for different scenes.
Robo reads each local file once before starting. Use trusted, reviewed
policies. To run a pair with matched starting observations, use
[`robo compare`](#compare-your-own-policies).

On the Mac used for the download, the archived sequences passed 7 of 9
requested trials. Lift and PickPlace passed all three each. Stack passed
1202 and failed 1203 and 1204. Changing just Stack to the hand-written
[axis example](../examples/robo/stack-axis.py.txt) gave 9 of 9 passes with
matching initial observations. The example was developed on these Stack
layouts. These runs evaluate saved code on selected scenes. They do not
measure the ability of a model to write new policies.

### Checkpoints and CI

Use a fresh `--out` directory. Before the first trial, `plan.json` records
the ordered cases, verification criteria, policy hashes, package versions
and source label. The plan hash covers the suite, policies, episodes and
observation settings. It excludes the machine, software revision and video
setting. Compare versions and initial observation hashes as well as the plan.
A dirty revision label requires a separate record of local changes.

| Output | What it includes |
|---|---|
| `bench.json` | Every planned episode, its outcome, action and cycle counts, initial observation hash and cleanup. Also printed by `--json` |
| `bench.html` | Filters, up to nine samples per recording, verifier checks and links to local reports |
| `bench.md` | Per-episode PR table, hashes and rerun command with placeholders for local files |
| `junit.xml` | One case per requested episode. Verification failures count as failures, unstarted episodes as skipped and other non-passes as errors |

Robo updates these files after each trial. Cancellation and unconfirmed
shutdown stop the suite. Remaining rows stay `not_run`. The score always
uses the original number of trials, even with filters. An execution error
and a failed independent task check have different statuses. An unconfirmed
shutdown takes precedence over the verifier result, which remains visible.
For CI, preserve the command's exit code. Expect 1 for the archived variation
example above. Use `smoke` for a check intended to pass.

**Save HTML** includes all rows and available camera samples, with local
report links removed. **JSON** omits the samples. Neither export includes
policy source or local paths. Review all evidence before sharing.
`--no-video` skips MP4 recording and previews. Sensor evidence, traces
and policy files remain in each episode directory. See the
[evaluation references](robotics-references.md) for design choices.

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
<summary>Worked example and 18 paired trials</summary>

Both runs on 1225 met the release check but only recorded 19 consecutive
stable cycles. The unchanged Stack verifier requires 20. In the copy, change
only the **last** `move_to` after release from `settle_steps=3` to
`settle_steps=5`. Repeating the run produced 21 stable cycles and a pass.
The copy still passed 1203 and 1204. On seed 1217 both versions stopped on
descent, before this change could affect the outcome. Can a different
grasp orientation preserve the 1204 result and recover 1217? Treat all
four seeds as development examples after looking at these results.

The [axis example](../examples/robo/stack-axis.py.txt) tries this. It keeps
the clearance variant's proximity checks, asks for X closure only when the
estimated X separation is smaller than Y, and uses five settling steps on
the final retreat. It leaves the controller, observation and scoring unchanged.

```sh
uv run --no-sync robo bench stack --policy stack=examples/robo/stack-axis.py.txt --open
uv run --no-sync robo compare stack --baseline examples/robo/stack-clearance.py.txt \
  --candidate examples/robo/stack-axis.py.txt --seeds 1202 1203 1204 1217 1224 1225 \
  1226 1227 1228 1229 1230 1231 1232 1233 1234 1235 1236 1237 --open
```

| [Paired runs](assets/stack-axis.json) | Clearance verified | Axis verified |
|---|---:|---:|
| Development cases 1202, 1203, 1204, 1217, 1224, 1225 | 4 of 6 | 6 of 6 |
| Additional seeds 1226–1237 with the policy held fixed | 11 of 12 | 12 of 12 |

All 18 starts matched and all 36 runs confirmed cleanup. On 1217 the
reference hit a motion limit before verification. That pair remains
inconclusive and the command exits 1. On 1225 and 1235 the reference
failed verification and the candidate passed. All other pairs passed on
both sides. Two changes were tested together. The small sample and added
control cycles limit what can be inferred about accuracy or efficiency.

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

By default, `demo`, `compare` and `bench` create unique directories under `robo-runs/`.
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
| 0 | Demo or every requested suite episode verified with clean shutdown, all comparisons conclusive with passing candidates, or requested diagnostic/report succeeded |
| 1 | Failed or inconclusive trial, incomplete cleanup, or missing doctor requirement |
| 2 | Usage, prerequisites or file error |
| 130 | Interrupted execution |

`robo doctor --json` checks package discovery and archived hashes. To test the
renderer, run `robo demo lift`. If a simulator fails to start, check the local
diagnostics and [installation guide](getting-started.md). For fresh model
generation use the [interactive workflow](getting-started.md#2-configure-a-vision-model-and-simulator).
