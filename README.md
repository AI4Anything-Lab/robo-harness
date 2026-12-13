# Robo Harness

**A robot can reach every target and still grab thin air.**

Robo is an open-source robotics harness. Ask a vision model to write a
policy for a simulated Panda arm, run it in MuJoCo and trace each movement
back to its Python source. An independent check tells you if the task succeeded.

**[Download the interactive replay](docs/assets/stack-1203.zip?raw=true)** ·
[Watch 10 seconds](docs/assets/robo-stack-1203.mp4) ·
[Try a policy change](docs/offline-lab.md#compare-your-own-policies)

Unzip and open `stack-1203.html` in a desktop browser. At 4.40 seconds,
look at the red block in each view. Both runs are recorded simulations.
You can inspect the code and scrub either run with no install or API key.

[简体中文](README.zh-CN.md) · [Live agent setup](docs/getting-started.md) · [Video gallery](https://ai4anything-lab.github.io/robo-showcase/) · [Evidence](docs/release/evidence.md) · [Contribute](CONTRIBUTING.md)

[![CI](https://github.com/AI4Anything-Lab/robo-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/AI4Anything-Lab/robo-harness/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

[![Robo replaying Stack in MuJoCo. The highlighted action and original policy line follow the camera as the arm stacks the red cube on the green cube.](docs/assets/robo-stack.gif)](docs/offline-lab.md)

*Stack, seed 1202. A fresh simulation of [two saved model-written policies](docs/demos/README.md).
The recording shows simulation time. The report also measures elapsed wall time.*

## Run it on an Apple Silicon Mac

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.
From a checkout of this revision, start at the third line.

```sh
git clone https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
uv sync --locked --extra simulator --no-dev
uv run --no-sync robo demo stack --open
```

Select **action 07** to see the placement target in the second policy and jump
to its camera frame. Scroll down to see whether the cubes stayed stacked after
release and whether the runtime confirmed the stop and released the lease.

This preview uses MuJoCo and Robosuite. The offline commands require the
source revision containing this guide. The older `robo-v0.1.2` tag lacks them.
[Installation help](docs/getting-started.md#slow-package-downloads) · [Offline guide](docs/offline-lab.md)

## Reproduce the missed grasp

On seed 1203, both policies reach all six motion targets. The original policy
closes the gripper on empty space. It uses coordinates the model chose for
seed 1202. The [hand-written example](examples/robo/stack-rgbd.py.txt) locates
both cubes from RGB-D samples before moving and passes the independent check.
Try both on matching starting views.

```sh
uv run --no-sync robo compare stack --seeds 1202 1203 \
  --candidate examples/robo/stack-rgbd.py.txt --open
```

Open **Replay pair** on seed 1203. Select a movement to compare its target,
actual position and source line. Change one policy and [run your own A/B
test](docs/offline-lab.md#compare-your-own-policies) with `--baseline`.
The generated `comparison.md` keeps every recorded outcome for a pull request.

**[First challenge · Can you solve seed 1225?](docs/offline-lab.md#first-challenge)**
Both examples pick up the red block and fail the independent stack check.
A timestamp that explains the failure is a useful first contribution.

## Run nine simulations with one command

[![Nine Panda trials with a missed grasp selected, sampled frames and independent checks](docs/assets/robo-variation.png)](docs/assets/robo-variation.zip?raw=true)

**[Download the offline dashboard](docs/assets/robo-variation.zip?raw=true)** and
open `robo-variation.html`. Filter by **Failed** to see the two Stack misses.
Lift and PickPlace each passed three layouts. Stack passed one of three.
The same saved policies ran in every layout of their scene, with zero model calls.

```sh
uv run --no-sync robo bench variation --open
uv run --no-sync robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

The first command returned 1 on the recorded run because two checks failed.
The second replaces only Stack with a [hand-written policy](examples/robo/stack-axis.py.txt).
It passed all nine on the same initial observations. These are development
cases. See the [18 paired runs](docs/assets/stack-axis.json) for additional
Stack layouts and the inconclusive pair.
[Suite guide and CI outputs](docs/offline-lab.md#run-a-suite) ·
[Evaluation design and references](docs/robotics-references.md)

| Try this | What to look for |
|---|---|
| `robo demo lift --open` | How the [original policy](docs/demos/lift/policy-1.py.txt) estimates a grasp from a point cloud |
| `robo demo pickplace --viewer` | A can transferred into its assigned bin in a live simulation |
| `robo report RUN_DIR --summary-only --out summary.html` | A smaller report without camera frames or policy source |
| `robo doctor --json` | Package versions and policy integrity checks for a bug report |

Prefix these commands with `uv run --no-sync` from the checkout. Runs stay in
`robo-runs/`. Review the contents before sharing. [See the 12-seed experiment](docs/offline-lab.md#stack-experiment)
including the failed descent, unverified runs and how to reproduce them.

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
