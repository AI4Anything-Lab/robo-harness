# Robo Harness

**Both robot arms reach all six targets. Only one picks up the cube.**

Robo runs robot policies in MuJoCo, links each movement to its Python source
and checks the result independently. Replay an archived model policy, change
one line or ask a vision model to write a new one.

**[Open the 3D Stack Lab](https://ai4anything-lab.github.io/robo-showcase/lab/#lang=en&mode=both)** ·
[Download for offline use](https://ai4anything-lab.github.io/robo-showcase/lab/robo-lab.zip) ·
[简体中文](README.zh-CN.md) · [Contribute](CONTRIBUTING.md)

[![Two simulated Panda arms on the same layout. One closes on empty space while the other lifts the red cube. Open the interactive 3D replay.](docs/assets/robo-lab.gif)](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1203&f=88&mode=both&lang=en)

At **4.40 s**, A has closed on coordinates from a previous layout. B used
depth samples to find both cubes. Rotate the view, switch to **Top** or
select a source line to inspect the decision. The browser replays recorded
simulation data. No install, account or API key required.

Already cloned the repo? Run **`./robo lab --open`** to explore all six
recorded cases offline. This only needs `unzip` and a browser.

[Try 35 release settings](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=tune) ·
[Find the outlier](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&panel=cloud) ·
[Explore 1,700 trials](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&panel=scores&layout=2297&policy=selected) ·
[Agent videos](https://ai4anything-lab.github.io/robo-showcase/) ·
[Model setup](docs/getting-started.md#2-configure-a-vision-model-and-simulator)

## Run the same experiment

On an Apple Silicon Mac, install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).
Already in the repository? Start at the third line.

```sh
git clone --depth 1 https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
./robo compare stack --seeds 1203 --candidate examples/robo/stack-rgbd.py.txt --orbit --open
```

The first run installs the simulation packages in `.venv-robo` with Python
3.12. Allow about 1 GB for this environment on macOS. Two fresh simulations
start from matched observations. The 3D page opens after both finish.
[Download help](docs/getting-started.md#slow-package-downloads) ·
[Offline guide](docs/offline-lab.md) · [CLI reference](docs/cli-reference.md#local-robo-commands)

| Try this | What to inspect |
|---|---|
| `scripts/macos/build.sh` | [Install Robo.app](docs/live.md#mac-app) on Apple Silicon running macOS 14+. Start in chat, preview a stack or sort four items, and inspect each move in the bundled simulator. Supports 3D picking, on-device dictation and model-guided plans. |
| `scripts/macos/Release.command` | [Build a verified Mac ZIP](docs/release/mac.md) with a checksum and a fresh launch test |
| `./robo live --scene PickPlaceAll --seed 2702 --open` | [Sort four packages](docs/live.md#four-item-sorting), change the remaining order during motion and inspect per-item replays |
| `./robo live --open` | [Steer a simulated Panda](docs/live.md) by text, pointer or optional voice. Press Esc to interrupt and close the tab to save a replay |
| `./robo demo stack --open` | Select action 07 to see the placement target and the model's original code |
| `./robo demo lift --open` | Follow a [point-cloud grasp](docs/demos/lift/policy-1.py.txt) |
| `./robo demo pickplace --viewer` | Watch the arm place a can in its bin |
| `./robo bench smoke --no-video` | Check all three tasks with zero model calls |
| `./robo doctor --json` | Check packages and archived policy hashes |

Runs stay in `robo-runs/` by default. Full HTML files include source code and
camera samples. Review them before sharing. For a compact report use
`./robo report RUN_DIR --summary-only --out summary.html`.

## Can you beat 134 cycles?

[Pick a height and a wait time](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=tune).
Each cell opens a recorded comparison against the same reference. Four
settings tie at 134 control cycles on layout 2025. **29 mm and 4 steps**
just clears the 20-cycle stability check. Recreate that pair locally.

```sh
./robo compare stack --seeds 2025 --release-mm 29 --settle-steps 4 --orbit --open
```

On 100 new layouts, this setting and both previous policies passed 99.
[One depth sample](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&panel=cloud)
explains the shared failure. On 2297 the red cube appears 90.28 mm wide
along Y, so the arm stays still. Filtering one point brings that span to
42.32 mm. [See the same arm complete the stack](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&f=90).

The [filter](examples/robo/stack-trim.py.txt) was developed on 2297. On
the next 100 layouts, both versions passed all 100. See the
[study, limitations and reproduction commands](docs/release-lab.md) or
[try a one-pair contribution](docs/release-lab.md#first-contribution).

<details>
<summary><strong>Earlier study · What changed in 6 mm?</strong></summary>

In [layout 2025](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&f=117&lang=en),
the red cube wobbles after release. The verifier requires 20 consecutive
stable cycles. Lowering the release target by 6 mm raised the count from
14 to 25. The run took two more control cycles.

[Compare the two lines](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=changes)
and select **5.25 s** next to line B68. Press Play to watch the release.

| Hand-written Stack policy | Passed out of 100 | Failed check | Stopped early |
|---|---:|---:|---:|
| [RGB-D](examples/robo/stack-rgbd.py.txt) | 78 | 15 | 7 |
| Change jaw direction only | 83 | 17 | 0 |
| Add two settling steps only | 92 | 1 | 7 |
| [Both changes](examples/robo/stack-axis.py.txt) | 99 | 1 | 0 |
| [Both changes and lower release](examples/robo/stack-gentle.py.txt) | 100 | 0 | 0 |

These are fixed simulated layouts 2000–2099. We used 2025 to develop the
last policy. On the next 100 layouts, **both final policies passed 100/100**.
The lower release cost 0.83 extra control cycles on average. These experiments
measure saved policies in one workcell. All 700 runs used RGB-D with H1 off
and zero model calls.

[Try the original challenge](docs/stack100.md#first-contribution) with
one matched pair or the full suite. See the
[per-seed results](docs/assets/stack100.json), [method](docs/stack100.md) and
[evaluation references](docs/robotics-references.md).

```sh
./robo bench stack100 --policy stack=examples/robo/stack-gentle.py.txt --no-video --open
```

</details>

<details>
<summary><strong>Earlier experiments and portable reports</strong></summary>

[![Nine Panda trials with a missed grasp selected, sampled frames and independent checks](docs/assets/robo-variation.png)](docs/assets/robo-variation.zip?raw=true)

[Download the nine-trial dashboard](docs/assets/robo-variation.zip?raw=true)
and open `robo-variation.html`. Select **Failed** to inspect two Stack misses.
The same saved policies ran on three layouts each of Lift, Stack and PickPlace.
They passed 7/9. Substituting the axis policy on Stack gave 9/9 on these
development layouts.

```sh
./robo bench variation --open
./robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

The first command returned 1 on the recorded run. See the
[12-seed experiment](docs/offline-lab.md#stack-experiment),
[18 paired runs](docs/assets/stack-axis.json),
[fixed-camera comparison](docs/assets/stack-1203.zip?raw=true) and
[10-second clip](docs/assets/robo-stack-1203.mp4).
[Suite guide and CI outputs](docs/offline-lab.md#run-a-suite)

</details>

## Give the agent a new task

Follow the [vision model and simulator setup](docs/getting-started.md).
This path uses your model provider and can incur charges.

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

Use `/robot` to inspect the simulated Panda. Try this prompt with the Lift profile.

> Connect to the simulated Panda, acquire a lease and arm it. Use the RGB-D
> observations to grasp and lift the red cube. Verify lift_object independently.
> Stop, confirm the stop ACK, disarm and release the lease. Report the task and
> cleanup results separately.

Robo checks policy syntax before dispatch, updates feedback on each motion cycle
and retains failed attempts. The runtime controls leases, arming and acknowledged
stops. The verifier can access simulator state that the visual policy cannot see.
The [architecture notes](docs/robo-code-as-policy-plan.md) explain the boundaries.

## What has an agent done?

| Recorded task | Inspect the evidence |
|---|---|
| Lift, Stack and PickPlaceCan | [Original videos, prompts, policies and results](docs/demos/README.md) |
| Four-object sorting and mid-task plan changes | [Interactive gallery](https://ai4anything-lab.github.io/robo-showcase/) |
| Square and round nut assembly | [Single-nut contract](docs/robo-nut-assembly-pilot.md) · [Dual-nut contract](docs/robo-dual-nut-pilot.md) |

These are selected simulated runs. They do not establish overall success rates,
arbitrary fixture discovery or readiness for physical robots. Some targets use
declared workcell specifications. See the [evidence ledger](docs/release/evidence.md)
for the scope of each result.

<details>
<summary><strong>Simulator settings and research status</strong></summary>

These settings apply to model-driven sessions. The offline commands fix RGB-D
and disable H1 to match the archived experiments.

Edit the `robo-mujoco` server's `[mcp_servers.env]` in your selected config
profile (`~/.robo/config.toml` for the first-run guide).
Restart Robo **and its simulator MCP subprocess** after changing these settings;
a device disconnect/reconnect alone does not reload process environment.

| Setting | Meaning |
|---|---|
| `ROBO_SIM_TASK` | Simulation task; use the matching [example](examples/robo/) |
| `ROBO_SIM_SEED` | Reproducible initial-scene seed |
| `ROBO_SIM_GEOMETRY_LIBRARY = "h1-v8-v9"` | Frozen H1, enabled by default; `"off"` disables it |
| `ROBO_SIM_SURFACE_INSPECTION = "true"` | Read-only surface interface, independent of H1; `"false"` disables it |
| `ROBO_SIM_OBSERVATION_MODE = "rgbd"` | Camera-based actor input; privileged mode is not a visual evaluation |
| `ROBO_SIM_HEADLESS = "true"` | Hide the Viewer; recording and simulation still run |
| `ROBO_SIM_PRESENTATION = "industrial"` | Display styling; actor RGB-D is unchanged |

Normal execution remains cancellable continuous execution, without task-wide
call/token/time/action quotas. Per-motion convergence limits, AST restrictions,
output-completeness checks and stop handling remain. Optional evaluation limits
must be declared separately. Backend per-response allowances are provider-specific.

**Research status.** H1 is a fixed, historical experiment asset. General surface
measurements and an offline geometry candidate support further research. An
automatic candidate → evaluation → promotion → rollback library-maintenance loop
is a future milestone, not a completed capability. Recent surface smoke results
do not establish improved manipulation success rates.

</details>

## Documentation

- [First run](docs/getting-started.md) and [detailed robot runbook](docs/robo-harness-local-runbook.md)
- [Evidence and limitations](docs/release/evidence.md)
- [Architecture and policy execution](docs/robo-code-as-policy-plan.md)
- [H1/RGB-D contract](docs/robo-h1-lift-runbook.md) and [surface observations](docs/robo-surface-observation.md)
- [General CLI reference](docs/cli-reference.md)
- [Release process](docs/release/README.md), [contributing](CONTRIBUTING.md), [security](SECURITY.md)

## License and attribution

Robo is an independent **AI4Anything-Lab** project. The preview targets Apple Silicon Mac, the Legacy CLI and simulated hardware.

[Apache-2.0](LICENSE). Robo builds on [Mistral Vibe](https://github.com/mistralai/mistral-vibe);
upstream notices are retained. See [asset and dependency provenance](NOTICE.md).
The preview is distributed from source. The inherited `mistral-vibe` distribution
name and `vibe` command aliases are compatibility details; installing/upgrading
the upstream PyPI package does not install/update this Robo fork.
