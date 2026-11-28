# Four-object PickPlace pilot

Set `ROBO_SIM_TASK=PickPlaceAll` in the simulator MCP environment (RGB-D required).
The existing `PickPlace` still selects the unchanged single-can variant; the default
scene remains Lift. Merge `examples/robo/pickplace-four-rgbd-h1.toml` without replacing
model/provider settings. This is native Robosuite 1.5.2 PickPlace with all four
objects and their original assigned bins. No controller or robot geometry changes.

## Actor observation and visual selection

Call `robo_observe` to view the aligned 512x512 RGB image. The actor identifies
milk/bread/cereal/can visually; the harness does not assign semantic labels from
simulator IDs. `state.task_goal.destinations` is the public fixed bin specification.
It is not live object perception.

`inspect_region(bbox_xyxy=[left,top,right,bottom], sequence=...)` is a read-only
camera query advertised as a non-destructive device action, available through the
normal lease/arm-checked Runtime and policy action interface. It uses top-left
pixel coordinates with exclusive right/bottom bounds. It returns a complete
receipt: `receipt["result"]["perception"]`, including `ok`, up to 128 metric
world-z-up `points`, the selected box and the source sequence. It consumes no
simulation cycles, does not change joints, and advances the snapshot sequence as
other commands do. Command/action accounting still records the query; distinguish
camera queries from physical commands in experiment reports.

The crop excludes the known source-bin walls/floor via the public fixture's inner
volume: X (-.08,.28), Y (-.48,-.02), Z (.835,1.1) meters. It uses only RGB-D and public
camera calibration, never object poses, segmentation IDs or task-scoring state.
Tightly crop a single object's visible surface. This is not semantic segmentation;
overlapping boxes can mix objects. It does not track identities across frames or
follow an object outside the source bin. Empty/occluded crops return `ok=false`.
An outdated sequence fails before any motion. Reobserve after movement and select
from the current image; do not reuse old pixel boxes blindly.

H1 is unchanged and optional. `resting_geometry` accepts crop points, but visible
surfaces can give biased geometry; helper `ok` is not proof of a valid grasp.

## Independent task and order verification

`verify("sort_objects", order=["can", "milk", "bread", "cereal"])` and the external
`robo_verify` use the same verifier. `order` is optional; when provided it must be a
permutation of the four inventory names. Overall success requires every object
in its native bin, gripper retreated, no grasp contact, and 20 consecutive control
cycles with <=2 mm peak-to-peak position and <=2 degrees orientation drift.

Every verification returns all four object checks and the first stable-placement
cycles, even while overall status is failed. Order success requires strictly
increasing first completion cycles in the requested order; simultaneous placements
cannot establish order. Later moving an already scored object does not rewrite
its first completion, and current placement/stability must still pass. `home`
clears task history and stability but never replenishes control cycles. Observe
and verify do not advance simulation to manufacture settling.

Scorer-only tests may place objects directly. Those fixtures are never passed to
an actor and must never be counted as autonomous success. This product verifier
uses private task truth and returns its verdict to the actor, so this is not a
claim of compliance with external benchmarks forbidding in-episode score feedback.

## Example task

“仅操作仿真，按罐头、牛奶、面包、麦片的顺序，把四件物品放进各自指定分区。
从当前图像识别物体，自主生成策略。逐件确认放置，最后独立验证全部物体及顺序，
停止并确认 ACK，释放租约。”

This local simulator setting introduces no core config field, so no Settings
Manager or Le Chat Web managed-config allowlist update is needed.

## Pilot outcome (2026-11-26)

Real Opus 5.5 CLI trials have not yet completed all four objects. The can-first
trial completed can, milk, and bread before cereal grasp difficulties and a
network read timeout. The original milk-first trial was operator-interrupted
during repeated read timeouts before any physical action. A separately labelled
720-second read-timeout trial completed milk then can, encountered cereal
approach/grasp failure, and ended on a service content-filter response. The
filtered generation was not dispatched or retried. All trials received fallback
stop acknowledgements and released their leases; none completed model-directed
end-to-end cleanup. No full-order or pause/resume success is claimed.

The source candidate stayed fixed. Relevant regression tests: 222 passed. The
read-timeout protocol changed between the original and final trial, so these
results are descriptive and must not be pooled as a matched success-rate study.

## Optional gripper orientation

`move_to(target_xyz=..., target_yaw_rad=...)` optionally aligns the gripper
vertically downward with the closing axis along world XY `[cos(yaw), sin(yaw)]`.
Angles are radians in [-pi, pi]. The complete orientation error and XYZ error
must both settle within tolerance for the same consecutive cycles. The existing
step/time/session limits and cancellation apply jointly, without a second budget.
No yaw preserves the existing XYZ-only behavior.

Robot proprioception `end_effector_quaternion_xyzw` refers to the grip site,
matching end_effector_position; it is not Robosuite's legacy wrist-body quaternion.
Rotate in free space before descent. Choose jaw direction and depth from current
visual geometry, accounting for palm clearance; H1 geometry is not a
collision-checked TCP target. No object truth is supplied by this interface.

The optional order parameter is explicitly marked in its JSON schema with
`x-robo-verification-refinement=true`: it adds order checks to the same four-object
postcondition. Runtime verification matching excludes only such declared
refinements from action identity comparison. Bound object parameters and unknown
extra parameters remain strict; freshness and snapshot checks are unchanged.
This prevents a passed ordered verification leaving the task incorrectly pending.

## Successful full CLI acceptance (2026-11-27)

After adding optional gripper pose control and fixing completion matching for the
explicit order refinement, a fresh seed 2701 real Opus 5.5 CLI run completed
can -> milk -> bread -> cereal. Both policy and external ordered verifiers passed;
the model stopped with ACK, released its lease, and ended naturally with no false
pending-verification warning. It used 27 model requests and 417 seconds, recovering
from three failed moves. Relevant final regression: 164 passed. This is one complete
acceptance record, not a measured general success rate. The earlier physically
successful run required operator interruption of the false-warning loop and is
retained separately.
