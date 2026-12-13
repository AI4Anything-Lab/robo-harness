# Run and compare robot policies locally

To inspect the six saved comparisons without installing simulation packages,
run `./robo lab --open` from a checkout. The shell launcher uses `unzip` to
extract one HTML file to a new temporary directory. Omit `--open` to print
the path without starting a browser. You can keep a copy of that file.
The lab replays recorded poses, camera samples and verdicts.

The offline commands use the existing hardware runtime, restricted policy
interpreter and independent simulator verifier. They do not load a model profile,
contact a model service or attach to devices configured via MCP. Installing
dependencies initially requires access to packages. Use the [source setup](getting-started.md)
on Apple Silicon Mac. The old `robo-v0.1.2` release predates these commands.

## First run

Use `./robo` with uv from the repository root. It creates a separate
Python 3.12 environment. If you have already installed the full CLI with
the simulator extra, you can substitute `uv run --no-sync robo`.

```sh
./robo doctor
./robo demo --list
./robo demo stack --open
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

## Inspect a 3D pair

[Open the 3D lab](https://ai4anything-lab.github.io/robo-showcase/lab/#mode=both&lang=en) or
[unzip the offline file](assets/robo-lab.zip?raw=true). Open `robo-lab.html`
in a recent browser. Start at **4.40 s** on 1203 and look at the red cube.
The **Top** view hides the wrist to show the two fingers. **Camera** shows
samples from the original recording with their own timestamps. The right
panel shows the current action per side and each run's final checks.
The shorter track holds its final frame.

**Compare code** opens the policy files active at this moment. For a run
with multiple policies, the selector switches files. The comparison shows
line edits with two lines of context. Select **All lines** for the remaining
source. A time button next to an edited action seeks both recordings to
that action's end. For example, [compare the release targets on 2025](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=changes)
and select **5.25 s** on line B68. The viewer reads text and recorded
actions locally. It never executes policy code.

| Layout | What to inspect |
|---|---|
| [1203](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1203&mode=both) | Both runs reached six targets. Only the RGB-D example picked up the cube |
| [1204](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1204&mode=both) | Descent stopped after 72 cycles. The pair is inconclusive |
| [1217](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1217&mode=both&view=top) | Which jaw direction stays clear of the support? A motion stop leaves this pair inconclusive |
| [1225](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1225&mode=both) | Both look stacked. A ended one cycle short of the stability check |
| [2025](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both) | A lower release target changed the number of consecutive stable cycles |
| [2297](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&panel=cloud) | A single isolated point prevented motion. The filtered policy completed the task |

[Try all 35 settings](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&panel=tune)
or run `./robo compare stack --seeds 2025 --release-mm 29 --settle-steps 4 --orbit --open`.
The [release study](release-lab.md) covers the selection rule and two subsequent
sets of layouts. A verified run with no actions shows its initial pose when
the recording consists of the initial and stop frames. No action is inferred.

Drag to rotate, scroll to zoom or choose a preset. Arrow keys step through
frames and Space controls playback when focus is outside controls. On the
website **Share moment** copies a URL with the layout, frame, view, language
and camera pose. Opened from disk, **Save view** exports the standalone page
with all its embedded data. No WebGL 2 support is needed for camera samples.

```sh
./robo compare stack --seeds 1203 --candidate examples/robo/stack-rgbd.py.txt --orbit --open
```

Use `--orbit` only with Stack. An eligible pair has matching starting
observations, aligned recordings and policies, and confirmed cleanup.
A stopped action may still have a complete recording and an inconclusive
verdict. A single eligible pair opens `SEED/orbit.html`. Multiple seeds
open the comparison index. A missing pose sequence disables the 3D export
and leaves the recorded result intact.

The 3D reconstruction uses a private copy of the recorded simulation state
after shutdown. The viewer rebuilds rigid-body transforms at 20 Hz. Lighting,
materials, table markings and contact shadows are for display. Only the
simulator verifier grades a run. The viewer has no control channel to the
simulator. The HTML contains full policy source, camera samples, geometry
and poses. Review before sharing.

## Run a suite

Start with the [offline dashboard](assets/robo-variation.zip?raw=true).
Unzip it, open `robo-variation.html` and select **Failed**. On Stack 1203
the final image shows the two cubes still on the table. Select 1202 to
see the successful stack. The samples show the order of events. For timing
and source lines, open an episode report from your own local run.

```sh
./robo bench --list
./robo bench smoke --no-video --out robo-runs/check
./robo bench variation --open
./robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

| Suite | Fixed scenes and seeds | Purpose |
|---|---|---|
| `smoke` (default) | Lift 911, Stack 1202, PickPlace 1302 | Check all three archived setups |
| `variation` | Lift 911–913, Stack 1202–1204, PickPlace 1302–1304 | Test each sequence on two nearby seeds |
| `stack` | Stack 1202, 1203, 1204, 1217, 1225 | Revisit known grasp and settling cases |
| `stack100` | Stack 2000–2099 | [Compare five policy variants](stack100.md) |
| `stack-next100` | Stack 2100–2199 | Check a second set of layouts |
| `stack-release100` | Stack 2200–2299 | Compare release settings on the set containing 2297 |
| `stack-recovery100` | Stack 2300–2399 | Compare the original and filtered measurements |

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
./robo compare stack --candidate examples/robo/stack-rgbd.py.txt \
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
./robo compare stack --baseline examples/robo/stack-rgbd.py.txt \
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
./robo compare stack --baseline examples/robo/stack-clearance.py.txt \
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
./robo bench stack --policy stack=examples/robo/stack-axis.py.txt --open
./robo compare stack --baseline examples/robo/stack-clearance.py.txt \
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
./robo demo pickplace --policy docs/demos/pickplace/rejected-policy.py.txt --open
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
./robo report RUN_DIR --summary-only --out summary.html
./robo report HARDWARE_RUNS_DIR --run RUN_ID --policies POLICY_DIR --out audit.html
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

## Build the viewer

The checked-in Three.js bundle is sufficient for `./robo compare`. To
change the viewer, use Node.js 20+ and npm in addition to a development
checkout with the simulator extra. The example generator reruns six pairs
and the 35-setting grid. It checks the paired verdicts and recording hashes
before writing the archive. Pass `--grid PATH` to reuse reviewed grid recordings.
The browser test uses an installed Google Chrome. Set `CHROME_PATH` for a
different Chromium executable.

```sh
npm --prefix scripts/robo-orbit ci
npm --prefix scripts/robo-orbit run build
uv run --no-sync python -m scripts.robo_orbit_examples robo-runs/lab
npm --prefix scripts/robo-orbit test -- "$PWD/robo-runs/lab/robo-lab.html"
```

Keep the bundle, template and reviewed [archive](assets/robo-lab.zip) in
sync. The browser test checks both a mocked HTTPS origin and a local file.
The [asset notices](../NOTICE.md) travel with the generated page.

### Build the hosted version

Use the reviewed six-pair page and a new output directory. The site builder
checks that the adjacent `robo-lab.zip` contains only the exact input HTML
before copying it to the site. With just the HTML it creates a ZIP. The
browser downloads the archive only on request. These commands build and
test the static files locally.

```sh
npm --prefix scripts/robo-orbit run site -- "$PWD/robo-runs/lab/robo-lab.html" "$PWD/robo-runs/site"
node scripts/robo-orbit/test-site.js robo-runs/site robo-runs/lab/robo-lab.html
```

The hosted page shows a preview for the selected layout. You can inspect
the [code changes](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=changes)
and [Stack100 results](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=scores)
while the page loads Three.js, recorded poses, the gripper and a simplified
arm from the same origin. A time you select in the comparison is queued
until the scene is ready.
**Arm** loads the full meshes. **Camera** loads the recorded samples.
Meshoptimizer runs only during the build and changes only the preview
geometry. Poses, policy source and verification data stay intact. The
browser test reconstructs the full data from the parts and checks it
against the original page. Keep `social.jpg` alongside the generated
files under `lab/` in the showcase repository. Download the standalone
[ZIP from the lab](https://ai4anything-lab.github.io/robo-showcase/lab/robo-lab.zip)
or [from this repository](assets/robo-lab.zip?raw=true) for all six cases and
all release settings offline.
