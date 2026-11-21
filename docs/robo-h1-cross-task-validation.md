# H1 defaults and cross-task validation

The simulator MCP server now defaults to **RGB-D + h1-v8-v9** for Lift, Stack
and native PickPlaceCan. The default task remains Lift. No experimental flag is
required. The lower-level adapter constructor retains its legacy defaults for
explicit programmatic callers; the server passes SimulatorSettings to it.

## Configure

Merge these fields into the existing **robo-mujoco MCP environment**, preserving
model/provider settings, and restart the CLI/simulator connection:

```toml
ROBO_SIM_TASK = "Lift" # or "Stack", "PickPlace"
ROBO_SIM_OBSERVATION_MODE = "rgbd"
ROBO_SIM_GEOMETRY_LIBRARY = "h1-v8-v9"
```

Omitting observation/library fields selects these defaults. An existing explicit
`ROBO_SIM_GEOMETRY_LIBRARY="off"` still wins; change it to enable H1 on an existing
installation. To disable H1, set it back to `off`; RGB-D remains unchanged.
Explicit `privileged` observation also requires `off` and is not visual evaluation.
The previous unshipped `ROBO_SIM_EXPERIMENTAL_H1` experiment gate is no longer needed.

From the repository root, launch using existing model credentials:

```bash
uv run --no-sync robo --legacy-harness --workdir .
```

H1 examples: `examples/robo/lift-rgbd-h1.toml`, `stack-rgbd-h1.toml`,
`pickplace-rgbd-h1.toml`. The `*-rgbd-off.toml` files remain explicit no-helper
comparison presets. Do not replace a complete existing config with an example.

## Evidence, 2026-11-21

Twelve real CLI trials, natural-language tasks only, no saved policy injection.
Stack seeds: 2301, 2307, 2311. PickPlaceCan seeds: 2401, 2407, 2411.
Each seed ran once off and once on, with interleaved task/order. Same Opus 5.5,
temperature 1, thinking off, existing 128000 response allowance and continuous
mode with no task-wide call/token/time/action quotas. No reruns or interim tuning.
Paired simulator initial states, clouds and initial model requests were checked.

| Task | Autonomous success off/on | Requests off/on | Mean seconds off/on | Output tokens off/on |
| --- | --- | --- | --- | --- |
| Stack | 3/3, 3/3 | 37, 28 | 160.38, 82.83 | 30578, 10414 |
| PickPlaceCan | 3/3, 3/3 | 31, 29 | 91.69, 87.83 | 13120, 9809 |

All on trials actually called H1: 15 Stack and 7 PickPlace calls. All twelve
completed independent task verification followed by actor stop ACK and lease
release. All off trials initially used forbidden ListComp syntax; on trials did
not. Stack 2311 off also recovered from a missed grasp, a post-stop action
rejection, and a 1159-node policy rejected by the existing 1000-node AST guard.
Both arms encountered connect/acquire ordering errors and corrected them.
No generation truncations or gateway retries occurred. Failures are included.

This supports lower generation/correction overhead, especially on Stack, **not a
proven success-rate gain**. PickPlace 2411 was slightly slower with H1. Function
and original documentation were tested together, not separately. Only three
pairs per task; this is not a full RoboWorld benchmark or real-hardware validation.
The user selected default-on after reviewing these results; the experiment itself
ran before the default change. Raw local evidence remains in the task workspace
under `outputs/h1-cross-task-20261121/` (REPORT.md, generation/CLI logs, policies,
13 video segments, independent verification, protocol and hash manifests).

## Unchanged contracts and limits

The original bundle SHA-256 remains
`5ff54ea07319e6e6a069a1274abd4c2f9c7a35ceb795c49f69ddcaaf8675bee8`.
This exposes only hash-verified `resting_geometry` and unmodified CAPABILITY.md.
It adds no task strategy, IK, imports, new controller, object truth or segmentation
IDs. Stack red/green clouds stay separate; the model chooses helper calls.
PickPlace's bin goal is a public fixed workcell specification.

Geometry `ok` is a computability/count flag, not visibility or grasp quality:
repeated points can give zero height with `ok=true`; removing the top can bias the
grasp while retaining `ok=true`. Independent task verification, leases, arming,
cancellation, stop ACK and release remain required. H1 cannot move the robot.

These defaults belong to local MCP SimulatorSettings, not VibeConfigSchema.
No Settings Manager or Le Chat Web schema/allowlist update is required.
