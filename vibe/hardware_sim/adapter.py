from __future__ import annotations

import asyncio
from contextlib import ExitStack
from datetime import UTC, datetime
import json
import logging
import math
from pathlib import Path
import struct
import time
from typing import Any, Literal
from uuid import uuid4
import zlib

from pydantic import JsonValue, ValidationError

from vibe.core.hardware import (
    ActionCapability,
    CommandReceipt,
    CommandStatus,
    DeviceCapabilityManifest,
    DeviceSnapshot,
    DeviceStatus,
    DeviceTransport,
    HardwareCommand,
    ObservationEvidence,
    ObservationModality,
    StopReceipt,
    VerificationCapability,
    VerificationCheck,
    VerificationReport,
    VerificationStatus,
)
from vibe.hardware_sim._motion_preview import DESCRIPTION as MOTION_PREVIEW_DESCRIPTION
from vibe.hardware_sim._nut_assembly import (
    NUT_CONTRACT,
    NUT_PAIR_CONTRACT,
    NUT_REGION_DESCRIPTION,
    NutEvaluator,
    NutPairEvaluator,
    nut_goal,
    nut_pair_goal,
    nut_region_cloud,
)
from vibe.hardware_sim._orbit import OrbitCapture
from vibe.hardware_sim._pickplace import (
    PlacementStability,
    pickplace_goal,
    verify_pickplace,
)
from vibe.hardware_sim._pickplace_all import SortingEvaluator, goals, region_cloud
from vibe.hardware_sim._presentation import SceneRecorder
from vibe.hardware_sim._surface import DESCRIPTION as SURFACE_DESCRIPTION
from vibe.hardware_sim._target_motion import run_target_motion
from vibe.hardware_sim._viewer import ViewerProcess
from vibe.hardware_sim.models import (
    MotionPreviewParameters,
    RegionInspectParameters,
    SceneInitializationReport,
    SimulatorTask,
    SortVerifyParameters,
    SurfaceFrameEvidence,
    SurfaceInspectParameters,
    TargetMoveParameters,
    TargetMoveReport,
)

MUJOCO_PANDA_DEVICE_ID = "mujoco-panda-1"
_CARTESIAN_DIMENSIONS = 3
_IMAGE_DIMENSIONS = 3
_RGB_CHANNELS = 3
_MAX_ACTION_STEPS = 200
_LIFT_HEIGHT_THRESHOLD_M = 0.04
_STACK_STABLE_CYCLES = 20
_STACK_LINEAR_SPEED_M_S = 0.01
_STACK_ANGULAR_SPEED_RAD_S = 0.1
_CAPTURE_CAMERA = "sideview"
_NUT_TASKS = {"NutAssemblySquare", "NutAssembly"}
_REGION_TASKS = {"PickPlaceAll", *_NUT_TASKS}

logger = logging.getLogger(__name__)


class RobosuiteSimulatorError(RuntimeError):
    pass


class RobosuiteSimulatorAdapter:
    def __init__(  # noqa: PLR0913, PLR0915 - explicit simulator boundary settings
        self,
        *,
        adapter_id: str = "robosuite",
        show_viewer: bool = True,
        control_frequency: int = 20,
        observation_mode: Literal["privileged", "rgbd"] = "privileged",
        geometry_library: Literal["off", "h1-v8-v9"] = "off",
        surface_inspection: bool = True,
        posture_control: Literal["legacy", "joint_aware"] = "legacy",
        presentation: Literal["classic", "industrial"] = "classic",
        seed: int | None = None,
        evidence_dir: Path | None = None,
        recording_dir: Path | None = None,
        orbit_capture: OrbitCapture | None = None,
        max_control_cycles: int | None = None,
        task: SimulatorTask = "Lift",
    ) -> None:
        if task not in {
            "Lift",
            "Stack",
            "PickPlace",
            "PickPlaceAll",
            "NutAssemblySquare",
            "NutAssembly",
        }:
            raise ValueError(
                "Only Lift, Stack, PickPlace, PickPlaceAll, NutAssemblySquare and NutAssembly are supported"
            )
        if (
            task in {"PickPlace", "PickPlaceAll", *_NUT_TASKS}
            and observation_mode != "rgbd"
        ):
            raise ValueError("PickPlace and NutAssembly require RGB-D observation mode")
        self._task: SimulatorTask = task
        self._camera = (
            "agentview"
            if task in {"PickPlace", "PickPlaceAll", *_NUT_TASKS}
            else _CAPTURE_CAMERA
        )
        self._pickplace_stability = PlacementStability()
        self._sorting = SortingEvaluator()
        self._nut = NutEvaluator()
        self._nut_pair = NutPairEvaluator()
        self._stack_stable_cycles = 0
        self._support_perception: dict[str, Any] = {}
        if geometry_library != "off" and observation_mode != "rgbd":
            raise ValueError("H1 requires RGB-D observation mode")
        self._observation_mode = observation_mode
        self._geometry_library = geometry_library
        self._surface_inspection = surface_inspection
        self._posture_control: Literal["legacy", "joint_aware"] = posture_control
        self._presentation = presentation
        self._scene_recorder: SceneRecorder | None = None
        self._presentation_failed = False
        self._seed = seed
        self._perception_sequence = -1
        self._perception: dict[str, Any] = {}
        self._surface_frame: tuple[Any, Any, Any] | None = None
        self._surface_source: SurfaceFrameEvidence | None = None
        self._sensor_epoch = uuid4().hex
        self._adapter_id = adapter_id
        self._show_viewer = show_viewer
        self._control_frequency = control_frequency
        self._evidence_dir = evidence_dir
        self._recording_dir = recording_dir
        self._orbit_capture = orbit_capture
        self._environment: Any | None = None
        self._video_writer: Any | None = None
        self._recording_path: Path | None = None
        self._viewer: ViewerProcess | None = None
        self._viewer_failed = False
        self._observation: dict[str, Any] = {}
        self._home_cube_position: list[float] = []
        self._scene_initialized = False
        self._scene_initializing = False
        self._initialization_report: SceneInitializationReport | None = None
        self._connected = False
        self._armed = False
        self._stopped = False
        self._sequence = 0
        if max_control_cycles is not None and (
            isinstance(max_control_cycles, bool) or max_control_cycles <= 0
        ):
            raise ValueError("Control cycle limit must be positive")
        self._max_control_cycles = max_control_cycles
        self._control_cycles_used = 0
        self._cleanup_step = False
        self._last_target_move: TargetMoveReport | None = None

    @property
    def adapter_id(self) -> str:
        return self._adapter_id

    async def discover(self) -> list[DeviceCapabilityManifest]:
        return [
            DeviceCapabilityManifest(
                device_id=MUJOCO_PANDA_DEVICE_ID,
                adapter_id=self.adapter_id,
                manufacturer="Franka Emika",
                model=f"Panda (Robosuite {self._task})",
                kind="robot_arm",
                transport=DeviceTransport.SIMULATOR,
                actions=[
                    ActionCapability(
                        name="home", description="Reset the Panda and task scene"
                    ),
                    ActionCapability(
                        name="move_cartesian",
                        description="Move the end effector in normalized XYZ control space",
                        parameters_schema={
                            "delta_xyz": {
                                "type": "array",
                                "minItems": 3,
                                "maxItems": 3,
                                "items": {
                                    "type": "number",
                                    "minimum": -1,
                                    "maximum": 1,
                                },
                            },
                            "steps": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                    ),
                    ActionCapability(
                        name="move_to",
                        description=(
                            "Track a fixed world-frame XYZ target in meters with fresh "
                            "proprioceptive feedback every 20Hz control cycle. Defaults: "
                            "72 total cycles, 30 seconds, 20 consecutive cycles within "
                            "tolerance_xyz=[0.006,0.006,0.008]m. No H1 required. "
                            "Optional target_yaw_rad [-pi,pi] selects a TOP-DOWN gripper "
                            "pose: jaws close along world XY [cos(yaw),sin(yaw)], "
                            "0 along X, pi/2 along Y. Full orientation AND XYZ must "
                            "settle; tolerance_orientation_rad defaults to 0.05. "
                            "Omitting yaw preserves the original XYZ-only semantics. "
                            "Rotate at clear height before descending; a geometric "
                            "grasp point is not a collision-free TCP target. Choose "
                            "jaw direction across the narrow object dimension and "
                            "leave palm clearance above the visible top surface. "
                            "Return a complete CommandReceipt dict, identical for "
                            "move_to(...) and act('move_to', ...). Read "
                            "receipt['result']['motion']['reached']; there is no "
                            "top-level receipt['motion']. result.motion contains "
                            "reached, reason, error_xyz, "
                            "error_max_m, cycles, settled_cycles, elapsed_seconds, "
                            "target_yaw_rad and orientation_error_rad (null without yaw). "
                            "Unreached returns FAILED and aborts the policy before "
                            "later stages. reached is control success, not lift success."
                        ),
                        parameters_schema=TargetMoveParameters.model_json_schema()[
                            "properties"
                        ],
                    ),
                    ActionCapability(
                        name="gripper_open", description="Open the Panda gripper"
                    ),
                    ActionCapability(
                        name="gripper_close", description="Close the Panda gripper"
                    ),
                ]
                + (
                    [
                        ActionCapability(
                            name="inspect_surface",
                            destructive=False,
                            description=SURFACE_DESCRIPTION,
                            parameters_schema=SurfaceInspectParameters.model_json_schema()[
                                "properties"
                            ],
                        )
                    ]
                    if self._observation_mode == "rgbd" and self._surface_inspection
                    else []
                )
                + (
                    [
                        ActionCapability(
                            name="inspect_region",
                            destructive=False,
                            description=NUT_REGION_DESCRIPTION
                            if self._task in _NUT_TASKS
                            else "Read-only RGB-D crop; no robot movement. Call robo_observe first to VIEW the 512x512 RGB image, identify the desired object visually, then select a tight pixel bbox [left,top,right,bottom] (right/bottom exclusive, top-left origin). Pass the observed snapshot.sequence; stale boxes are rejected. Return result.perception (points/ok/etc), at most 128 meter world-z-up surface points inside the public SOURCE bin above its floor. This is NOT semantic segmentation; a box covering multiple objects mixes their geometry. Empty/occluded boxes return ok=false. No tracking outside source bin. Use resting_geometry on result.perception.points if ok. Every query is a normal lease/arm-checked command receipt, and advances observation sequence but zero simulation cycles.",
                            parameters_schema=RegionInspectParameters.model_json_schema()[
                                "properties"
                            ],
                        )
                    ]
                    if self._task in _REGION_TASKS
                    else []
                )
                + (
                    [
                        ActionCapability(
                            name="preview_motion",
                            destructive=False,
                            description=MOTION_PREVIEW_DESCRIPTION,
                            parameters_schema=MotionPreviewParameters.model_json_schema()[
                                "properties"
                            ],
                        )
                    ]
                    if self._task in _NUT_TASKS
                    else []
                ),
                verifications=[
                    VerificationCapability(
                        name=self._verification_criterion,
                        description=(
                            "Verify BOTH nuts on their assigned pegs, fully seated, released, retreated and stable for 20 cycles. Reports current square_* and round_* progress; one complete part is not overall success. No cycles advanced."
                            if self._task == "NutAssembly"
                            else "Verify native square nut insertion, peg inside the hole, released, retreated and stable for 20 cycles. No cycles are advanced by verification."
                            if self._task in _NUT_TASKS
                            else "Verify all four objects in their native assigned bins, released, retreated and stable for 20 cycles. Optional order must be a permutation of milk/bread/cereal/can; checks chronological FIRST stable placements, not later claim order. Every check reports per-object progress even when overall status failed. No extra cycles are advanced by verification."
                            if self._task == "PickPlaceAll"
                            else "Verify the can is released in its assigned bin, robot "
                            "retreated and object settled for 20 control cycles."
                            if self._task == "PickPlace"
                            else "Verify red cube stacked on green cube, released, with "
                            "official Stack success and low object velocities for "
                            "20 consecutive control cycles (1 simulation second)."
                            if self._task == "Stack"
                            else "Verify from observed contact and scene state that the "
                            "cube is grasped and lifted"
                        ),
                        parameters_schema=(
                            SortVerifyParameters.model_json_schema()["properties"]
                            if self._task == "PickPlaceAll"
                            else {}
                        ),
                        applicable_actions=[
                            "home",
                            "move_cartesian",
                            "move_to",
                            "gripper_open",
                            "gripper_close",
                        ],
                    )
                ],
                metadata={
                    "environment": self._task,
                    "default_verification": self._verification_criterion,
                    "control_mode": "osc_pose",
                    "dof": 7,
                    "has_viewer": self._show_viewer,
                    "records_video": self._recording_dir is not None,
                    "is_physical": False,
                    "observation_mode": self._observation_mode,
                    "geometry_library": self._geometry_library,
                    "surface_inspection": self._surface_inspection
                    and self._observation_mode == "rgbd",
                    "geometry_notes": self._geometry_notes(),
                    "geometry_notes_version": self._geometry_notes_version(),
                    "control_cycle_limit": self._max_control_cycles,
                    "control_cycle_budget": "All motion/gripper cycles share this session limit; stop cleanup is separate. home/connect/arm do not refill it.",
                    "perception_contract": NUT_PAIR_CONTRACT
                    if self._task == "NutAssembly"
                    else NUT_CONTRACT
                    if self._task in _NUT_TASKS
                    else (
                        "RGB-D world-z-up meters; camera top-left origin. "
                        if self._task == "PickPlaceAll"
                        else "RGB-D: state.perception contains red-rgbd-v1 points (max 128), centroid, ok/count, metric world-z-up. Check ok before motion. end_effector_position is robot proprioception. delta_xyz is normalized per-step control (0.05 m scale), not a meter target."
                    )
                    + (
                        " Stack adds state.support_perception: green-rgbd-v1 points and centroid of the green support cube, same camera/time/frame/units. Both clouds use RGB colors and aligned depth only. Task: release the red cube on top of the green cube, retreat and allow settling; verify stack_objects."
                        if self._task == "Stack"
                        else " PickPlaceAll uses native four-object PickPlace. state.task_goal lists milk/bread/cereal/can and their fixed destination XY. Call robo_observe to view the RGB image and choose each object visually. state.perception is camera metadata, not a point cloud. Use inspect_region(bbox_xyxy=[left,top,right,bottom],sequence=...) to get a bounded source-bin point cloud; reobserve when a crop is ambiguous or after motion. Boxes are ephemeral pixel selections, not persistent object IDs. Never assume left-to-right order equals semantic labels. No hidden object truth or simulator segmentation IDs are supplied. Use sort_objects with the requested order to verify all four native bins and placement sequence."
                        if self._task == "PickPlaceAll"
                        else " PickPlace uses native PickPlaceCan. state.perception is the red can (not a cube). state.task_goal gives the public fixed destination bin and wall height from the workcell specification, NOT sensed object state. Camera is agentview. Move the can to its assigned bin, release, retreat, settle and verify place_object. Red-cloud centroid is visible surface geometry, not object center or a guaranteed grasp pose."
                        if self._task == "PickPlace"
                        else ""
                    ),
                },
            )
        ]

    @property
    def _verification_criterion(self) -> str:
        return {
            "Lift": "lift_object",
            "Stack": "stack_objects",
            "PickPlace": "place_object",
            "PickPlaceAll": "sort_objects",
            "NutAssemblySquare": "assemble_nut",
            "NutAssembly": "assemble_nuts",
        }[self._task]

    async def connect(self, device_id: str) -> DeviceSnapshot:
        self._validate_device(device_id)
        if self._scene_initializing:
            raise RobosuiteSimulatorError("MuJoCo scene initialization is in progress")
        self._stopped = False
        try:
            self._ensure_environment()
            if self._posture_control == "joint_aware":
                from vibe.hardware_sim._posture import load_solver

                await asyncio.to_thread(load_solver)
            await self._initialize_scene()
        except BaseException:
            self._close_environment()
            raise
        self._connected = True
        self._armed = False
        self._stopped = False
        self._sequence += 1
        self._render()
        return self._snapshot()

    async def arm(self, device_id: str) -> DeviceSnapshot:
        self._validate_connected(device_id)
        self._armed = True
        self._stopped = False
        self._sequence += 1
        return self._snapshot()

    async def disarm(self, device_id: str) -> DeviceSnapshot:
        self._validate_connected(device_id)
        self._armed = False
        self._sequence += 1
        return self._snapshot()

    async def observe(self, device_id: str) -> DeviceSnapshot:
        self._validate_connected(device_id)
        return self._snapshot(capture_evidence=True)

    async def verify(
        self, device_id: str, criterion: str, parameters: dict[str, JsonValue]
    ) -> VerificationReport:
        self._validate_connected(device_id)
        if criterion == self._verification_criterion and self._task in _NUT_TASKS:
            if parameters:
                raise ValueError(f"{criterion} takes no parameters")
            evaluator = self._nut_pair if self._task == "NutAssembly" else self._nut
            return evaluator.verify(
                self._require_environment(), self._snapshot(capture_evidence=True)
            )
        if criterion == "sort_objects" and self._task == "PickPlaceAll":
            request = SortVerifyParameters.model_validate(parameters)
            return self._sorting.verify(
                self._require_environment(),
                self._snapshot(capture_evidence=True),
                list(request.order) if request.order is not None else None,
            )
        if criterion == "place_object" and self._task == "PickPlace":
            return verify_pickplace(
                self._require_environment(),
                self._snapshot(capture_evidence=True),
                self._pickplace_stability,
            )
        if criterion == "stack_objects" and self._task == "Stack":
            return self._verify_stack()
        if criterion != "lift_object" or self._task != "Lift":
            raise RobosuiteSimulatorError(
                f"Unsupported MuJoCo verification criterion: {criterion}"
            )
        del parameters
        snapshot = self._snapshot(capture_evidence=True)
        evidence_ids = [item.evidence_id for item in snapshot.evidence]
        grasped = self._is_grasped()
        cube_height = self._cube_height_above_table(self._float_values("cube_pos"))
        lifted = (
            isinstance(cube_height, int | float)
            and cube_height > _LIFT_HEIGHT_THRESHOLD_M
        )
        status = (
            VerificationStatus.PASSED
            if grasped and lifted
            else VerificationStatus.FAILED
        )
        return VerificationReport(
            device_id=device_id,
            criterion=criterion,
            status=status,
            observed_at=datetime.now(UTC),
            snapshot_sequence=self._sequence,
            checks=[
                VerificationCheck(
                    name="object_grasped",
                    status=(
                        VerificationStatus.PASSED
                        if grasped
                        else VerificationStatus.FAILED
                    ),
                    observed=grasped,
                    expected="true",
                    evidence_ids=evidence_ids,
                ),
                VerificationCheck(
                    name="object_lifted",
                    status=(
                        VerificationStatus.PASSED
                        if lifted
                        else VerificationStatus.FAILED
                    ),
                    observed=lifted,
                    expected=(
                        f"cube at least {_LIFT_HEIGHT_THRESHOLD_M:.2f} m above the table"
                    ),
                    evidence_ids=evidence_ids,
                ),
            ],
            summary=(
                "The cube is grasped and lifted."
                if status is VerificationStatus.PASSED
                else "The lift task postconditions are not satisfied."
            ),
            evidence=snapshot.evidence,
            evidence_ids=evidence_ids,
        )

    def _stack_settled(self) -> bool:
        """Evaluator only: never expose object state to the actor's perception."""
        environment = self._require_environment()
        if not environment._check_success():
            return False
        for cube in (environment.cubeA, environment.cubeB):
            velocity = environment.sim.data.get_joint_qvel(cube.joints[0])
            if math.dist(velocity[:3], (0, 0, 0)) >= _STACK_LINEAR_SPEED_M_S:
                return False
            if math.dist(velocity[3:], (0, 0, 0)) >= _STACK_ANGULAR_SPEED_RAD_S:
                return False
        return True

    def _verify_stack(self) -> VerificationReport:
        snapshot = self._snapshot(capture_evidence=True)
        evidence_ids = [item.evidence_id for item in snapshot.evidence]
        official = bool(self._require_environment()._check_success())
        stable = (
            self._stack_stable_cycles >= _STACK_STABLE_CYCLES and self._stack_settled()
        )
        return VerificationReport(
            device_id=MUJOCO_PANDA_DEVICE_ID,
            criterion="stack_objects",
            status=VerificationStatus.PASSED
            if official and stable
            else VerificationStatus.FAILED,
            observed_at=datetime.now(UTC),
            snapshot_sequence=self._sequence,
            checks=[
                VerificationCheck(
                    name="official_stack_released",
                    status=VerificationStatus.PASSED
                    if official
                    else VerificationStatus.FAILED,
                    observed=official,
                    expected="true",
                    evidence_ids=evidence_ids,
                ),
                VerificationCheck(
                    name="stable_stack",
                    status=VerificationStatus.PASSED
                    if stable
                    else VerificationStatus.FAILED,
                    observed=self._stack_stable_cycles,
                    expected="20 consecutive cycles: official Stack success, linear speed <0.01 m/s and angular speed <0.1 rad/s for both cubes",
                    evidence_ids=evidence_ids,
                ),
            ],
            summary="Red cube released and stably stacked on green."
            if official and stable
            else "Stack postconditions not satisfied.",
            evidence=snapshot.evidence,
            evidence_ids=evidence_ids,
        )

    async def execute(self, command: HardwareCommand) -> CommandReceipt:
        self._validate_connected(command.device_id)
        if not self._armed:
            raise RobosuiteSimulatorError("MuJoCo Panda is not armed")
        started_at = datetime.now(UTC)
        try:
            result = await self._apply_action(command.action, command.parameters)
        except (ValueError, RobosuiteSimulatorError) as exc:
            if command.action != "inspect_surface":
                raise
            return CommandReceipt(
                command_id=command.command_id,
                device_id=command.device_id,
                status=CommandStatus.FAILED,
                started_at=started_at,
                completed_at=datetime.now(UTC),
                result={},
                error="Invalid inspect_surface parameters"
                if isinstance(exc, ValidationError)
                else str(exc),
            )
        # Surface queries preserve the observed state and cached RGB-D frame.
        # Command IDs/traces still distinguish and count every query.
        if command.action != "inspect_surface":
            self._sequence += 1
        failed = (
            command.action == "move_to"
            and self._last_target_move is not None
            and not self._last_target_move.reached
        )
        return CommandReceipt(
            command_id=command.command_id,
            device_id=command.device_id,
            status=CommandStatus.FAILED if failed else CommandStatus.COMPLETED,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            result=result,
            error=(
                f"move_to did not reach target: {self._last_target_move.reason}"
                if failed and self._last_target_move is not None
                else None
            ),
        )

    async def stop(self, device_id: str, reason: str) -> StopReceipt:
        self._validate_device(device_id)
        self._armed = False
        if not self._stopped:
            self._stopped = True
            self._sequence += 1
            if self._environment is not None and (
                self._task not in _NUT_TASKS or self._scene_initialized
            ):
                self._cleanup_step = True
                try:
                    self._step_once(self._zero_action())
                finally:
                    self._cleanup_step = False
        self._finish_recording()
        return StopReceipt(
            device_id=device_id,
            acknowledged=True,
            observed_at=datetime.now(UTC),
            message=f"MuJoCo simulator stopped: {reason}",
        )

    async def disconnect(self, device_id: str) -> None:
        self._validate_device(device_id)
        self._close_environment()

    async def aclose(self) -> None:
        self._close_environment()

    @property
    def _mode(self) -> str:
        if self._stopped:
            return "stopped"
        if self._armed:
            return "armed"
        return "idle"

    def _ensure_environment(self, *, camera_enabled: bool | None = None) -> None:
        if self._environment is not None:
            return
        try:
            import robosuite
        except ModuleNotFoundError as exc:
            raise RobosuiteSimulatorError(
                "Robosuite is not installed; run `uv sync --extra simulator`"
            ) from exc
        if camera_enabled is None:
            camera_enabled = self._observation_mode == "rgbd" or any((
                self._evidence_dir,
                self._recording_dir,
            ))
        environment = robosuite.make(
            env_name={"PickPlace": "PickPlaceCan", "PickPlaceAll": "PickPlace"}.get(
                self._task, self._task
            ),
            robots="Panda",
            # The native Viewer renders a state mirror in its own process.
            # Robosuite only needs an offscreen context when evidence or MP4
            # capture is enabled in this simulator process.
            has_renderer=False,
            has_offscreen_renderer=camera_enabled,
            use_camera_obs=camera_enabled,
            camera_names=self._camera,
            camera_depths=self._observation_mode == "rgbd",
            seed=self._seed,
            camera_heights=512 if self._task in _REGION_TASKS else 384,
            camera_widths=512 if self._task in _REGION_TASKS else 384,
            ignore_done=True,
            reward_shaping=False,
            control_freq=self._control_frequency,
            hard_reset=False,
        )
        self._environment = environment
        self._sensor_epoch = uuid4().hex
        self._scene_initialized = False
        self._initialization_report = None
        self._observation = environment.reset()
        self._stack_stable_cycles = 0
        self._pickplace_stability.reset()
        self._sorting.reset()
        self._nut.reset()
        self._nut_pair.reset()
        self._home_cube_position = self._float_values("cube_pos")

    async def _initialize_scene(self) -> None:
        if self._task not in _NUT_TASKS or self._scene_initialized:
            return
        from vibe.hardware_sim._scene_initialization import settle_nut_scene

        environment = self._require_environment()
        self._scene_initializing = True
        try:
            self._initialization_report = await settle_nut_scene(
                environment,
                cancelled=lambda: self._stopped or self._environment is not environment,
            )
        finally:
            self._scene_initializing = False
        if self._initialization_report.reason != "settled":
            raise RobosuiteSimulatorError(
                f"Scene initialization failed: {self._initialization_report.reason}"
            )
        # Publish RGB, depth and proprioception from the same settled state. Warmup
        # never feeds task-grading stability, recording, or physical action budgets.
        self._observation = environment._get_observations(force_update=True)
        self._perception_sequence = -1
        self._scene_initialized = True

    async def _inspect_surface(
        self, parameters: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        if not self._surface_inspection:
            raise RobosuiteSimulatorError("Surface inspection is disabled")
        request = SurfaceInspectParameters.model_validate(parameters)
        if request.sequence != self._sequence:
            raise RobosuiteSimulatorError(
                "Stale RGB selection; call robo_observe and select from the current image"
            )
        from vibe.hardware_sim._surface import inspect_frame

        self._camera_perception()
        if self._surface_frame is None or self._surface_source is None:
            raise RobosuiteSimulatorError("No calibrated RGB-D frame available")
        epoch = self._sensor_epoch
        report = await asyncio.to_thread(
            inspect_frame, self._surface_frame, self._surface_source, request
        )
        if (
            self._stopped
            or not self._connected
            or self._sensor_epoch != epoch
            or self._sequence != request.sequence
        ):
            raise asyncio.CancelledError
        return {"surface": report.model_dump(mode="json")}

    async def _apply_action(  # noqa: PLR0915 - existing guarded device action dispatch
        self, action_name: str, parameters: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        match action_name:
            case "inspect_surface" if self._observation_mode == "rgbd":
                return await self._inspect_surface(parameters)
            case "preview_motion" if self._task in _NUT_TASKS:
                from vibe.hardware_sim._motion_preview import preview_motion

                return {
                    "preview": await preview_motion(
                        self, MotionPreviewParameters.model_validate(parameters)
                    )
                }
            case "inspect_region" if self._task in _REGION_TASKS:
                request = RegionInspectParameters.model_validate(parameters)
                if request.sequence != self._sequence:
                    raise RobosuiteSimulatorError(
                        "Stale RGB selection; call robo_observe and select from the current image"
                    )
                from vibe.hardware_sim._perception import metric_camera

                depth, intrinsic, pose = metric_camera(
                    self._require_environment().sim,
                    self._camera,
                    self._observation[f"{self._camera}_depth"][::-1],
                )
                extract = nut_region_cloud if self._task in _NUT_TASKS else region_cloud
                cloud = extract(
                    self._camera_image(), depth, intrinsic, pose, request.bbox_xyxy
                )
                cloud.update(
                    sequence=self._sequence, observed_at=datetime.now(UTC).isoformat()
                )
                return {"perception": cloud}
            case "move_to":
                report = await self._move_to(
                    TargetMoveParameters.model_validate(parameters)
                )
                return {"motion": report.model_dump(mode="json")}
            case "home":
                self._sensor_epoch = uuid4().hex
                self._scene_initialized = False
                self._initialization_report = None
                self._observation = self._require_environment().reset()
                self._stack_stable_cycles = 0
                self._pickplace_stability.reset()
                self._sorting.reset()
                self._nut.reset()
                self._nut_pair.reset()
                try:
                    await self._initialize_scene()
                except BaseException:
                    self._close_environment()
                    raise
                self._perception_sequence = -1
                self._home_cube_position = self._float_values("cube_pos")
                self._render()
            case "move_cartesian":
                delta = parameters.get("delta_xyz")
                if not isinstance(delta, list) or len(delta) != _CARTESIAN_DIMENSIONS:
                    raise RobosuiteSimulatorError(
                        "move_cartesian requires three delta_xyz values"
                    )
                values = [self._normalized_number(value) for value in delta]
                steps = self._step_count(parameters.get("steps", 20))
                action = self._zero_action()
                action[:3] = values
                await self._step(action, steps=steps)
            case "gripper_open":
                action = self._zero_action()
                action[-1] = -1.0
                await self._step(action, steps=20)
            case "gripper_close":
                action = self._zero_action()
                action[-1] = 1.0
                await self._step(action, steps=20)
            case _:
                raise RobosuiteSimulatorError(
                    f"Unsupported MuJoCo simulator action: {action_name}"
                )
        return {"state": self._state(self._mode)}

    async def _step(self, action: Any, *, steps: int) -> None:
        for _ in range(steps):
            if self._stopped:
                raise asyncio.CancelledError
            self._step_once(action)
            await self._after_step()

    async def _after_step(self) -> None:
        await asyncio.sleep(1 / self._control_frequency if self._show_viewer else 0)

    def _step_once(self, action: Any) -> None:
        if not self._cleanup_step and self._cycles_remaining() == 0:
            raise RobosuiteSimulatorError("Session control cycle budget exhausted")
        self._observation, *_ = self._require_environment().step(action)
        if self._task == "Stack":
            self._stack_stable_cycles = (
                self._stack_stable_cycles + 1 if self._stack_settled() else 0
            )
        if self._task == "PickPlace":
            self._pickplace_stability.observe(self._require_environment())
        if self._task == "PickPlaceAll":
            self._sorting.observe(self._require_environment())
        if self._task == "NutAssembly":
            self._nut_pair.observe(self._require_environment())
        elif self._task == "NutAssemblySquare":
            self._nut.observe(self._require_environment())
        if not self._cleanup_step:
            self._control_cycles_used += 1
        self._perception_sequence = -1
        self._render()

    def _cycles_remaining(self) -> int | None:
        if self._max_control_cycles is None:
            return None
        return max(0, self._max_control_cycles - self._control_cycles_used)

    def _end_effector_position(self) -> tuple[float, float, float]:
        values = self._float_values("robot0_eef_pos")
        if len(values) != _CARTESIAN_DIMENSIONS or not all(map(math.isfinite, values)):
            raise RobosuiteSimulatorError("Invalid end-effector proprioception")
        return (values[0], values[1], values[2])

    def _world_delta_action(self, error: tuple[float, float, float]) -> Any:
        import numpy as np

        controller = (
            self
            ._require_environment()
            .robots[0]
            .composite_controller.part_controllers["right"]
        )
        if controller.input_type != "delta":
            raise RobosuiteSimulatorError("move_to requires the delta OSC controller")
        delta = np.asarray(error)
        if controller.input_ref_frame == "base":
            delta = controller.origin_ori.T @ delta
        elif controller.input_ref_frame != "world":
            raise RobosuiteSimulatorError("Unsupported OSC reference frame")
        action = self._zero_action()
        action[:3] = np.clip(delta / 0.05, -1.0, 1.0)
        return action

    async def _prepare_posture(
        self, request: TargetMoveParameters, *, deadline: float, stack: ExitStack
    ) -> bool:
        if self._posture_control != "joint_aware" or request.target_yaw_rad is None:
            return False
        await asyncio.sleep(0)
        from vibe.hardware_sim._posture import joint_reference

        env = self._require_environment()
        robot = env.robots[0]
        controller = robot.composite_controller.part_controllers["right"]
        reference = joint_reference(
            env.sim.model._model,
            position_indexes=robot._ref_joint_pos_indexes,
            joint_indexes=robot._ref_joint_indexes,
            site_id=robot.eef_site_id["right"],
            robot_positions=env.sim.data.qpos[robot._ref_joint_pos_indexes],
            request=request,
            deadline=min(deadline, time.monotonic() + 1.0),
        )
        await asyncio.sleep(0)
        if reference is None:
            return False
        import numpy as np

        previous = controller.initial_joint.copy()
        stack.callback(setattr, controller, "initial_joint", previous)
        controller.initial_joint = np.asarray(reference)
        return True

    # Only the interactive simulator opts into progress-based motion.
    # Policy, MCP and offline preview callers retain their explicit budgets.
    _interactive_motion: bool = False

    async def _move_to(self, request: TargetMoveParameters) -> TargetMoveReport:
        with ExitStack() as stack:
            posture_used = False
            started = time.monotonic()

            async def prepare() -> None:
                nonlocal posture_used
                posture_used = await self._prepare_posture(
                    request, deadline=started + request.timeout_seconds, stack=stack
                )

            path = None
            trace = None
            if self._evidence_dir is not None:
                self._evidence_dir.mkdir(parents=True, exist_ok=True)
                path = self._evidence_dir / f"motion-{uuid4().hex}.jsonl"
                trace = stack.enter_context(path.open("w"))

            async def advance(error: tuple[float, float, float]) -> None:
                action = self._world_delta_action(error)
                if request.target_yaw_rad is not None:
                    from vibe.hardware_sim._pose_control import top_down_error

                    rotation_error = top_down_error(
                        request.target_yaw_rad,
                        self._float_values("robot0_eef_quat_site"),
                    )
                    controller = (
                        self
                        ._require_environment()
                        .robots[0]
                        .composite_controller.part_controllers["right"]
                    )
                    if controller.input_ref_frame == "base":
                        rotation_error = controller.origin_ori.T @ rotation_error
                    # Same native OSC scaling as XYZ; no controller gain changes.
                    import numpy as np

                    action[3:6] = np.clip(rotation_error / 0.5, -1.0, 1.0)
                self._step_once(action)
                if trace is not None:
                    trace.write(
                        json.dumps({
                            "session_cycle": self._control_cycles_used,
                            "target_xyz": request.target_xyz,
                            "position_xyz": self._end_effector_position(),
                            "delta_xyz": [float(v) for v in action[:3]],
                            "target_yaw_rad": request.target_yaw_rad,
                            "orientation_error_rad": orientation_error(),
                        })
                        + "\n"
                    )
                    trace.flush()
                await self._after_step()

            def orientation_error() -> float | None:
                if request.target_yaw_rad is None:
                    return None
                from vibe.hardware_sim._pose_control import top_down_error

                return float(
                    sum(
                        v * v
                        for v in top_down_error(
                            request.target_yaw_rad,
                            self._float_values("robot0_eef_quat_site"),
                        )
                    )
                    ** 0.5
                )

            def measured_orientation_error() -> float:
                value = orientation_error()
                assert value is not None
                return value

            def with_evidence(report: TargetMoveReport) -> TargetMoveReport:
                return report.model_copy(
                    update={
                        "posture_reference_used": posture_used,
                        "trace_uri": path.resolve().as_uri()
                        if path is not None
                        else None,
                    }
                )

            def finish(report: TargetMoveReport) -> None:
                self._last_target_move = with_evidence(report)
                if not report.reached:
                    # Fail closed even if a direct adapter caller ignores the receipt.
                    self._armed = False

            report = await run_target_motion(
                request,
                position=self._end_effector_position,
                advance=advance,
                cycles_used=lambda: self._control_cycles_used,
                cycles_remaining=self._cycles_remaining,
                stopped=lambda: self._stopped,
                finish=finish,
                orientation_error=measured_orientation_error
                if request.target_yaw_rad is not None
                else None,
                prepare=prepare,
                interactive_period=1 / self._control_frequency
                if self._interactive_motion
                else None,
            )
            return with_evidence(report)

    def _render(self) -> None:
        if self._environment is None:
            return
        self._publish_viewer_state()
        self._record_presentation_state()
        if self._orbit_capture is not None:
            self._orbit_capture.record(self._environment.sim)
        image = self._camera_image()
        if image is None:
            return
        self._record_frame(image)

    def _record_presentation_state(self) -> None:
        if (
            self._presentation != "industrial"
            or self._recording_dir is None
            or self._presentation_failed
        ):
            return
        try:
            if self._scene_recorder is None:
                self._scene_recorder = SceneRecorder(
                    self._recording_dir, self._control_frequency
                )
            env = self._require_environment()
            self._scene_recorder.write(env.sim.model, env.sim.data)
        except Exception:
            self._presentation_failed = True
            logger.warning("Display-only state recording unavailable", exc_info=True)

    def _publish_viewer_state(self) -> None:
        if not self._show_viewer or self._viewer_failed:
            return
        if self._viewer is None:
            self._viewer = (
                ViewerProcess(industrial=True)
                if self._presentation == "industrial"
                else ViewerProcess()
            )
        try:
            simulation = self._require_environment().sim
            self._viewer.publish(simulation.model, simulation.data)
        except Exception:
            logger.warning("Robo simulator Viewer failed", exc_info=True)
            try:
                self._viewer.close()
            except Exception:
                logger.warning("Robo simulator Viewer cleanup failed", exc_info=True)
            self._viewer = None
            self._viewer_failed = True

    def _zero_action(self) -> Any:
        lower_bound, _ = self._require_environment().action_spec
        return lower_bound * 0.0

    def _require_environment(self) -> Any:
        if self._environment is None:
            raise RobosuiteSimulatorError("MuJoCo Panda is not connected")
        return self._environment

    def _snapshot(self, *, capture_evidence: bool = False) -> DeviceSnapshot:
        status = DeviceStatus.CONNECTED
        if self._stopped:
            status = DeviceStatus.STOPPED
        elif self._armed:
            status = DeviceStatus.ARMED
        evidence = self._capture_rgb_evidence() if capture_evidence else []
        return DeviceSnapshot(
            device_id=MUJOCO_PANDA_DEVICE_ID,
            status=status,
            sequence=self._sequence,
            observed_at=datetime.now(UTC),
            state=self._state(self._mode),
            evidence=evidence,
        )

    def _capture_rgb_evidence(self) -> list[ObservationEvidence]:
        if self._evidence_dir is None:
            return []
        image = self._camera_image()
        if image is None:
            return []
        height, width, channels = image.shape
        if channels != _RGB_CHANNELS:
            return []
        captured_at = datetime.now(UTC)
        evidence_id = uuid4().hex
        self._evidence_dir.mkdir(parents=True, exist_ok=True)
        path = (self._evidence_dir / f"{evidence_id}.png").resolve()
        path.write_bytes(_encode_rgb_png(image))
        return [
            ObservationEvidence(
                evidence_id=evidence_id,
                source_id=self._camera,
                modality=ObservationModality.RGB,
                captured_at=captured_at,
                sequence=self._sequence,
                mime_type="image/png",
                uri=path.as_uri(),
                width=width,
                height=height,
            )
        ]

    def _state(self, mode: str) -> dict[str, Any]:
        end_effector_position = self._float_values("robot0_eef_pos")
        cube_position = self._float_values("cube_pos")
        state = {
            "mode": mode,
            "environment": self._task,
            "viewer": self._viewer is not None and self._viewer.is_running,
            "joint_positions": self._float_values("robot0_joint_pos"),
            "end_effector_position": end_effector_position,
            "end_effector_quaternion_xyzw": self._float_values("robot0_eef_quat_site"),
            "gripper_positions": self._float_values("robot0_gripper_qpos"),
            "cube_position": cube_position,
            "grasped": self._is_grasped()
            if self._observation_mode == "privileged"
            else False,
            "cube_height_above_table_m": self._cube_height_above_table(cube_position),
            "gripper_to_cube_distance_m": self._distance(
                end_effector_position, cube_position
            ),
            "cube_displacement_from_home_m": self._distance(
                self._home_cube_position, cube_position
            ),
            "recording_uri": (
                self._recording_path.as_uri()
                if self._recording_path is not None
                else None
            ),
            "control_cycles_used": self._control_cycles_used,
            "control_cycles_remaining": self._cycles_remaining(),
            "last_target_move": (
                self._last_target_move.model_dump(mode="json")
                if self._last_target_move is not None
                else None
            ),
        }

        if self._observation_mode == "rgbd":
            for key in (
                "cube_position",
                "grasped",
                "cube_height_above_table_m",
                "gripper_to_cube_distance_m",
                "cube_displacement_from_home_m",
            ):
                state.pop(key)
            state["perception"] = self._camera_perception()
            if self._task == "Stack":
                state["support_perception"] = self._support_perception
        if self._task == "PickPlace":
            state["task_goal"] = pickplace_goal()
        if self._task == "PickPlaceAll":
            state["task_goal"] = goals()
        if self._task in _NUT_TASKS:
            state["task_goal"] = (
                nut_pair_goal() if self._task == "NutAssembly" else nut_goal()
            )
            state["scene_initialization"] = (
                self._initialization_report.model_dump(mode="json")
                if self._initialization_report is not None
                else None
            )
        return state

    def _geometry_notes_version(self) -> str | None:
        from vibe.core.hardware._geometry import H1_NOTES_VERSION

        return None if self._geometry_library == "off" else H1_NOTES_VERSION

    def _geometry_notes(self) -> str | None:
        if self._geometry_library == "off":
            return None
        from vibe.core.hardware._geometry import h1_description

        return h1_description()

    def _camera_perception(self) -> dict[str, Any]:
        if self._perception_sequence == self._sequence:
            return self._perception
        import numpy as np

        from vibe.hardware_sim._perception import (
            green_point_cloud,
            metric_camera,
            red_point_cloud,
        )

        simulation = self._require_environment().sim
        rgb = self._camera_image()
        if rgb is None:
            raise RobosuiteSimulatorError("RGB-D camera returned no RGB frame")
        raw_depth = self._observation[f"{self._camera}_depth"][::-1]
        depth, intrinsic, pose = metric_camera(simulation, self._camera, raw_depth)
        result = (
            {
                "version": "rgbd-region-v1",
                "image_size_wh": [512, 512],
                "requires_region": True,
            }
            if self._task in _REGION_TASKS
            else red_point_cloud(rgb, depth, intrinsic, pose)
        )
        result.update(
            sequence=self._sequence,
            observed_at=datetime.now(UTC).isoformat(),
            intrinsics=intrinsic.tolist(),
            camera_to_world=pose.tolist(),
            image_origin="top-left",
            depth_convention="optical-z-meters",
        )
        if self._task == "Stack":
            self._support_perception = green_point_cloud(rgb, depth, intrinsic, pose)
            self._support_perception.update({
                key: result[key]
                for key in (
                    "sequence",
                    "observed_at",
                    "intrinsics",
                    "camera_to_world",
                    "image_origin",
                    "depth_convention",
                )
            })
        if self._evidence_dir is not None:
            self._evidence_dir.mkdir(parents=True, exist_ok=True)
            path = self._evidence_dir / f"rgbd-{self._sequence}-{uuid4().hex}.npz"
            np.savez_compressed(
                path, rgb=rgb, depth=depth, intrinsics=intrinsic, camera_to_world=pose
            )
            result["rgbd_uri"] = path.resolve().as_uri()
            if self._task == "Stack":
                self._support_perception["rgbd_uri"] = result["rgbd_uri"]
        from vibe.hardware_sim._surface import frame_evidence

        self._surface_source = frame_evidence(
            rgb=rgb,
            depth=depth,
            intrinsics=intrinsic,
            pose=pose,
            epoch=self._sensor_epoch,
            camera=self._camera,
            sequence=self._sequence,
            simulation_time_s=float(simulation.data.time),
            control_cycles_used=self._control_cycles_used,
            reported_at=result["observed_at"],
            rgbd_uri=result.get("rgbd_uri"),
        )
        self._surface_frame = (depth.copy(), intrinsic.copy(), pose.copy())
        result["surface_frame"] = self._surface_source.model_dump(mode="json")
        self._perception = result
        self._perception_sequence = self._sequence
        return result

    def _camera_image(self) -> Any | None:
        image = self._observation.get(f"{self._camera}_image")
        if image is None or getattr(image, "ndim", None) != _IMAGE_DIMENSIONS:
            return None
        if image.shape[2] != _RGB_CHANNELS:
            return None
        return image[::-1]

    def _record_frame(self, image: Any) -> None:
        if self._recording_dir is None:
            return
        import cv2

        cv2_module: Any = cv2
        height, width, _ = image.shape
        if self._video_writer is None:
            self._recording_dir.mkdir(parents=True, exist_ok=True)
            recording_id = uuid4().hex
            self._recording_path = (
                self._recording_dir / f"mujoco-panda-{recording_id}.mp4"
            ).resolve()
            self._video_writer = cv2.VideoWriter(
                str(self._recording_path),
                cv2_module.VideoWriter_fourcc(*"mp4v"),
                float(self._control_frequency),
                (width, height),
            )
            if not self._video_writer.isOpened():
                self._video_writer.release()
                self._video_writer = None
                self._recording_path = None
                raise RobosuiteSimulatorError("Could not open MuJoCo MP4 recorder")
        self._video_writer.write(image[..., ::-1])

    def _finish_recording(self) -> None:
        writer = self._video_writer
        if writer is None:
            return
        writer.release()
        self._video_writer = None

    def _float_values(self, key: str) -> list[float]:
        return [float(value) for value in self._observation.get(key, [])]

    def _is_grasped(self) -> bool:
        environment = self._require_environment()
        return bool(
            environment._check_grasp(
                gripper=environment.robots[0].gripper,
                object_geoms=environment.cubeA
                if self._task == "Stack"
                else environment.objects[environment.object_id]
                if self._task == "PickPlace"
                else environment.cube,
            )
        )

    def _cube_height_above_table(self, cube_position: list[float]) -> float:
        if len(cube_position) != _CARTESIAN_DIMENSIONS:
            return 0.0
        environment = self._require_environment()
        table_height = float(environment.model.mujoco_arena.table_offset[2])
        return cube_position[2] - table_height

    @staticmethod
    def _distance(first: list[float], second: list[float]) -> float:
        if len(first) != len(second) or not first:
            return 0.0
        return math.dist(first, second)

    def _close_environment(self) -> None:
        failure: Exception | None = None
        try:
            self._finish_recording()
        except Exception as exc:
            failure = exc

        scene_recorder = self._scene_recorder
        if scene_recorder is not None:
            try:
                scene_recorder.close()
            except Exception:
                logger.warning(
                    "Display-only state recording could not finalize", exc_info=True
                )
            else:
                self._scene_recorder = None
        self._presentation_failed = False

        environment = self._environment
        if environment is not None:
            try:
                environment.close()
            except Exception as exc:
                if failure is None:
                    failure = exc
            else:
                self._environment = None

        viewer = self._viewer
        if viewer is not None:
            try:
                viewer.close()
            except Exception:
                logger.warning("Robo simulator Viewer cleanup failed", exc_info=True)
            else:
                self._viewer = None
        self._viewer_failed = self._viewer is not None
        self._scene_initialized = False
        self._initialization_report = None
        self._perception_sequence = -1
        self._perception = {}
        self._surface_frame = None
        self._surface_source = None
        self._support_perception = {}
        self._pickplace_stability.reset()
        self._stack_stable_cycles = 0
        self._observation = {}
        self._home_cube_position = []
        self._connected = False
        self._armed = False
        self._stopped = False
        if failure is not None:
            raise failure

    @staticmethod
    def _normalized_number(value: JsonValue) -> float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise RobosuiteSimulatorError("delta_xyz values must be numbers")
        number = float(value)
        if not -1 <= number <= 1:
            raise RobosuiteSimulatorError("delta_xyz values must be between -1 and 1")
        return number

    @staticmethod
    def _step_count(value: JsonValue) -> int:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 1 <= value <= _MAX_ACTION_STEPS
        ):
            raise RobosuiteSimulatorError("steps must be an integer from 1 to 200")
        return value

    @staticmethod
    def _validate_device(device_id: str) -> None:
        if device_id != MUJOCO_PANDA_DEVICE_ID:
            raise RobosuiteSimulatorError(f"Unknown simulated device: {device_id}")

    def _validate_connected(self, device_id: str) -> None:
        self._validate_device(device_id)
        if not self._connected:
            raise RobosuiteSimulatorError("MuJoCo Panda is not connected")
        if self._task in _NUT_TASKS and not self._scene_initialized:
            raise RobosuiteSimulatorError("MuJoCo scene initialization is not complete")


__all__ = [
    "MUJOCO_PANDA_DEVICE_ID",
    "RobosuiteSimulatorAdapter",
    "RobosuiteSimulatorError",
]


def _encode_rgb_png(image: Any) -> bytes:
    height, width, channels = image.shape
    if channels != _RGB_CHANNELS:
        raise RobosuiteSimulatorError("RGB evidence must have exactly three channels")
    rows = b"".join(b"\x00" + image[row].tobytes() for row in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"".join([
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", header),
        chunk(b"IDAT", zlib.compress(rows)),
        chunk(b"IEND", b""),
    ])
