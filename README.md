# Robo Harness

**Language in. Motion out. Evidence kept.**

An open-source embodied-agent harness: the model writes a policy, the robot executes
it, and an independent verifier checks the result.

[Watch the demos](https://ai4anything-lab.github.io/robo-showcase/) ·
[Get started](docs/getting-started.md) · [Evidence](docs/release/evidence.md) ·
[Contribute](CONTRIBUTING.md)

[![CI](https://github.com/AI4Anything-Lab/robo-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/AI4Anything-Lab/robo-harness/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

<p align="center"><img src="distribution/zed/icons/robo.svg" alt="Robo" width="112"></p>

Robo is an independent project by **AI4Anything-Lab**, built on Mistral Vibe.
The developer preview targets **Apple Silicon Mac + MuJoCo/Robosuite Panda
simulation + the Legacy CLI**. It is not a production industrial controller or a
real-robot safety certification. Source lives in `vibe/` on this repository's `main`.

## What makes it useful

- **Code as policy.** Natural-language tasks become restricted Python programs
  that observe, act and verify. Incomplete model output is rejected before dispatch.
- **Feedback at execution time.** Fixed-target moves update feedback each control
  cycle. Reached/error/termination receipts remain distinct from task success.
- **Auditable execution.** Policies, tool events, observations, independent results
  and recordings are retained, including rejected policies and failed attempts.
- **Explicit device lifecycle.** Leases, arming, cancellation and acknowledged
  stops go through the runtime. Fallback cleanup is reported separately.
- **Reusable geometry.** Frozen H1 helpers and read-only surface measurements run
  outside the policy sandbox. They do not open arbitrary Python imports or grant
  file/network access to policies.

## Watch an agent work

[![Robo Lift recording](docs/demos/lift/preview.gif)](docs/demos/lift/recording.mp4)

[Full Lift video](docs/demos/lift/recording.mp4) ·
[Original model-written policy](docs/demos/lift/policy-1.py.txt) ·
[Task and verification](docs/demos/README.md)

The gallery includes original policies alongside the videos, not hand-written
replacement scripts. Videos show simulation time; the result cards report wall
time including model waits. Selected successes are not overall success rates.

| Environment/task | What the demonstrations show | Evidence |
|---|---|---|
| Lift | Grasp and lift a cube; independent `lift_object` check | [Video + policy](docs/demos/README.md) |
| Stack | Stack two cubes; release and verify | [Video + policy](docs/demos/README.md) |
| PickPlaceCan | Transfer a can into a specified bin | [Video + policy](docs/demos/README.md) |
| Four-object PickPlace | Multi-object sorting, requested order and changed plans | [Interactive gallery](https://ai4anything-lab.github.io/robo-showcase/) |
| Square-nut assembly | Orient, transport and fit a square nut | [Task contract](docs/robo-nut-assembly-pilot.md) |
| Dual-nut assembly | Fit square and round nuts, with per-object verification | [Task contract](docs/robo-dual-nut-pilot.md) |

Pause/resume and change-of-plan are interaction demonstrations, not separate
benchmarks. Workcell targets may use publicly declared fixture specifications;
that does not demonstrate locating arbitrary unseen fixtures.
See the [evidence ledger](docs/release/evidence.md) for dates, versions and limits.

## Run on your Mac

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git, then:

```sh
git clone --branch robo-v0.1.2 https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
uv sync --locked --extra simulator --no-dev
```

Next follow the [first-run guide](docs/getting-started.md) to configure your own
vision-capable model provider and the simulator. Once configured:

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

Use `/robot` to connect to the simulated Panda, then ask:

> Connect to the simulated Panda, acquire a lease and arm it. Use the available
> RGB-D observations to grasp and lift the red cube. Independently verify
> lift_object, then stop, confirm the stop ACK, disarm and release the lease.
> Report task verification and cleanup separately.

The guide explains approvals, recordings, cancellation and troubleshooting. A
model API account is required; no model weights or credentials are bundled.
Keep `--no-sync` when launching so the optional simulator dependencies stay installed.

## Capabilities and configuration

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

**RSI status:** H1 is a fixed, historical experiment asset. General surface
measurements and an offline geometry candidate support further research. An
automatic candidate → evaluation → promotion → rollback library-maintenance loop
is a future milestone, not a completed capability. Recent surface smoke results
do not establish improved manipulation success rates.

## Documentation

- [First run](docs/getting-started.md) and [detailed robot runbook](docs/robo-harness-local-runbook.md)
- [Evidence and limitations](docs/release/evidence.md)
- [Architecture and policy execution](docs/robo-code-as-policy-plan.md)
- [H1/RGB-D contract](docs/robo-h1-lift-runbook.md) and [surface observations](docs/robo-surface-observation.md)
- [General CLI reference](docs/cli-reference.md)
- [Release process](docs/release/README.md), [contributing](CONTRIBUTING.md), [security](SECURITY.md)

## License and attribution

[Apache-2.0](LICENSE). Robo builds on [Mistral Vibe](https://github.com/mistralai/mistral-vibe);
upstream notices are retained. See [asset and dependency provenance](NOTICE.md).
The preview is distributed from source. The inherited `mistral-vibe` distribution
name and `vibe` command aliases are compatibility details; installing/upgrading
the upstream PyPI package does not install/update this Robo fork.
