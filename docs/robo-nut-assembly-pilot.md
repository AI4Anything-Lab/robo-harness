# Single square-nut pilot

Use the native Robosuite 1.5.2 `NutAssemblySquare` environment. This is an
experimental simulation task, not physical hardware acceptance.

## Select the device environment

Merge `examples/robo/nut-assembly-rgbd-h1.toml` into the existing project MCP
configuration, preserving the model/provider. Restart the simulator connection.
Then run `uv run --no-sync robo --legacy-harness --workdir .`.
The simulator default remains Lift; H1 and controller defaults are unchanged.
Only the simulator's existing task enum is extended; no managed model-config
field or Le Chat allowlist change is needed.

Natural task: “把桌上的方形螺母套到对应方柱上，松爪撤离并独立验证；
完成后停止、确认 ACK，释放租约。”

## Contract

- 512×512 aligned RGB-D, top-left image origin, optical-Z depth in meters,
  camera-to-world transform, world Z up. The agent chooses current pixel crops.
- `inspect_region` is read-only, lease/arm checked, rejects stale sequences,
  returns at most 128 points above the public table plane. It has no simulator
  object poses, segmentation IDs, semantic tracking or hole detector.
- Static public CAD: square peg center (0.23,0.1), top Z .95, width .032 m;
  nut bore .0455 m, outer ring .0875 m, thickness .02 m and side handle.
  These are fixture/object design dimensions, not the live nut transform.
- H1 is unchanged: it describes visible surface geometry. Its centroid is not
  necessarily the nut hole center, nor the gripper-to-hole offset.
- Existing `move_to` yaw/position feedback, per-action limits, cancellation,
  failed-stage blocking, lease and stop ACK semantics are unchanged. No new
  force-controlled insertion or contact-force sensor is claimed.

## Independent verification

`assemble_nut` advances zero control cycles. It checks native success, full
square-peg containment through both faces of the nut bore, seating height,
release/retreat, and 20 cycles with <=2 mm / 2 degree pose drift. Verification
alone may use simulator truth. The actor never receives the live nut pose.
A reached motion or proximity to the peg is not task success.

## Evidence boundaries

Scorer unit tests use private simulator pose fixtures only to test false positives.
No-model control probes verify reachable pose/descent and failure blocking;
they do not count as autonomous task success and are not supplied to the model.
The real CLI trial uses only the natural-language task and public contract.

### Joint posture and display modes

The opt-in simulator setting `ROBO_SIM_POSTURE_CONTROL=joint_aware` lets
orientation-targeted `move_to` compute a bounded robot-only joint reference for
the native OSC nullspace. This addresses recorded near-joint-limit stalls. The
reference is restored after every move, including cancellation and errors.
Planning consumes the existing move deadline (at most one second); the requested
cycle budget, position/orientation tolerances, torque gains and independent task
grading remain unchanged. `move_cartesian` and moves without yaw retain their
semantics. This is not collision-free planning or contact-force control.
The default remains `ROBO_SIM_POSTURE_CONTROL=legacy`. A three-scene autonomous
check did not demonstrate improved assembly success, so the new reference stays
experimental despite its recorded control-only improvement.

`ROBO_SIM_PRESENTATION=industrial` styles only the separate Viewer model and
records model/qpos/mocap frames beside the original camera recordings. The
actor's RGB-D, calibration, physics and scoring are unchanged. The default is
`classic`. Render an industrial video with:

```sh
uv run --no-sync python scripts/robo_render_workcell.py /absolute/path/to/scene-ID --output /absolute/path/to/workcell.mp4
```

The renderer performs forward kinematics on the saved frames, never physics
steps or policy execution. Metallic appearance and decorative fixtures are
presentation only; these are simulation demonstrations, not factory deployment
or throughput measurements. Both settings belong to the simulator MCP environment,
not VibeConfig; no Settings Manager/Le Chat managed-config schema change is needed.

### Robot-only route preview

`act("preview_motion", poses_xyzyaw=[[x,y,z,yaw], ...])` accepts 2–6 world-meter /
radian poses estimated by the agent. It rehearses the full proposed approach,
grasp, lift and transfer before the actual grasp. Parallel-jaw angles separated
by pi share a closing axis but may have different reachable robot paths.
The clone uses the current robot joint positions/velocities and native controller;
no live object poses, images, contacts or score enter it. Movable-object contacts
are disabled. This is **not** collision-safe planning or loaded-grasp prediction.

Read `result.preview.ok`, `completed_waypoints`, `failed_index`, `reason`,
`virtual_cycles`, `elapsed_seconds` and per-waypoint `motions`. A failed preview
should trigger path revision before physical movement. A successful preview must
still be followed by normal movement receipts, real grasp checks and independent
`assemble_nut`. Query a fresh observation before subsequent `inspect_region`.

Default: 200 virtual cycles per waypoint, one shared 30-second deadline including
setup; maximum 400 cycles per waypoint / 60 seconds. Setup is synchronous and may
finish after the deadline; then no virtual move begins. The clone closes on failure,
timeout or cancellation. Physical budgets, controller, AST, H1 and tolerances do
not change. Preview adds bounded planning compute, so historical runs without it
are not equal-compute comparisons. This is simulator-only, not a VibeConfig field;
Settings Manager and Le Chat managed config need no schema changes.
