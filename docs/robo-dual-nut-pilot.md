# Dual-specification nut assembly pilot

Native Robosuite 1.5.2 `NutAssembly` keeps both nuts in the scene. This extends
`NutAssemblySquare`; it does not change the default Lift task or existing single-nut
selection, model, H1 bundle, controller, AST rules or action limits.

## Setup and task

Merge `examples/robo/dual-nut-assembly-rgbd-h1.toml` into the active
MCP configuration (`~/.robo/config.toml` for the [first-run guide](getting-started.md)),
preserving model/provider settings and replacing the existing robo-mujoco block.
Quit Robo and its simulator MCP process, then start a fresh process:

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

Existing `~/.vibe` profile users can omit the `VIBE_HOME` override. Reconnect in
the new process; reconnecting inside the old process does not reload its environment.
The environment is selected on the robot's simulator connection, not through a
new user-facing task picker. No VibeConfig, Settings Manager or Le Chat schema
change is needed: only the simulator's existing task enum is extended.

Natural-language task:

> Inspect the parts on the table. Fit the square nut onto the square peg and the
> round nut onto the round peg. Choose the order yourself. Release and inspect
> each part, then independently verify both and stop with ACK and lease release.

## Observation and control

The agent sees aligned 512x512 metric RGB-D and public camera calibration.
`inspect_region` and H1 return bounded surface geometry, not object identity,
pose or hole-center truth. Identify the brass square part and steel round part
from the current image, not by assuming their positions. A crop may include more
than one object. Reobserve after moving and estimate the handle-to-hole offset.

`state.task_goal.objects.square` and `.round` provide fixed fixture and object
CAD. Square peg XY is [0.23,0.1], round peg XY [0.23,-0.1]; both tops are z=.95 m.
The round peg radius is .02 m. The native round nut uses an octagonal collision
bore, with conservative minimum inradius .03117 m, thickness .02 m and handle
center .06 m from the hole in its local frame. These are fixed design dimensions,
not sensed object poses or grasp targets.

Both parts must settle before initial RGB-D/Viewer/recording. The same bounded
`nut-settle-v1` loop checks both active nuts; a quiet square alone is insufficient.
Initialization does not count toward actor control cycles or grading history.
Cancellation or failure closes the environment without exposing a ready snapshot.

`move_to`, `move_cartesian`, lease/arm, failure blocking and stop ACK retain their
semantics. Robot-only `preview_motion` uses the same workcell and controller but
copies only robot state, excludes movable-object contact/payload and never proves
actual grasp or assembly. No collision-free or force-controlled insertion claim.

## Independent grading

Use `assemble_nuts` with no parameters. It advances zero physics cycles and
returns `square_*` and `round_*` checks even before overall completion:

- Native per-object check on its assigned peg; swapping shapes fails.
- Peg fully contained through both faces of the bore, upright within five degrees,
  nut center between .825 and .845 m. The round cylinder is checked analytically
  against all octagonal bore walls, including tilt; coarse native proximity is
  insufficient.
- Released and TCP more than .06 m away.
- Twenty control cycles with at most 2 mm / 2 degree pose drift.

Both parts must pass in the current scene. Completion is not latched forever:
regrasping or disturbing the first part can revoke its result. A first-part pass
with the other pending is useful progress, not whole-task success. End-to-end
acceptance additionally requires policy-internal and external grading plus
agent-initiated stop ACK and lease release. Fallback cleanup is reported separately.

Boundary fixtures may use private simulator state only to test grading, never as
actor input or policy injection. Tests cover partial progress, both completed,
wrong peg, offset/tilted near misses, grasped parts, stale earlier completion,
reset, second-part initialization failure, cancellation and the real MCP preview.
