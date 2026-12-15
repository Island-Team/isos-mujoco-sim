# Native simulator and retained RPC

[中文](../../docs_cn/core/native_cn.md) · [Docs](../README.md)

The native engine loads package-owned MJCF, resets deterministically, steps physics, renders observations, and computes evaluator-only truth. The retained gRPC route below is available only on direct launches; managed services use [adapter control](adapter.md).

<a id="mujoco-core-design"></a>
## MuJoCo core design

The simulator core owns scene loading, deterministic reset, physics, rendering, and private benchmark scoring. IsOS verifies and configures an exact package service; EOS manages robot-side admission, health, and Stop. Native and RoboCasa services supply device data through private endpoints without exposing benchmark ground truth.

The native developer launcher and the IsOS package both execute `eos-mujoco-sim`. Each invocation owns one `SimEngine` instance from `src/mujoco/engine.h`; the separate `mujoco-core` developer executable also links the same `mujoco_core` library. Admission and lifecycle vary by launch mode, while scene loading, reset, stepping, commands, snapshots, camera rendering, and private scoring remain in that core. RoboCasa uses upstream Gym and `robocasa_core.Hardware` in an isolated Python service; it does not call the native C++ `SimEngine` API.

`SimEngine::Execute` returns the same `CommandResult` to development and package callers: `accepted`, `error_code`, `timestamp_ns` (simulation nanoseconds), and `sequence` (physics step counter). The core captures time and sequence while holding the execution lock at the outcome, including rejection and interruption; an unloaded engine reports zero metadata. The result remains unchanged as physics advances. The strict service forwards this metadata and retains it for identical command retries rather than attaching a pre-execution snapshot. Base drive acceptance commits a leased target; arm and relative navigation success follow their existing bounded motion checks. This result adds no completion or Stop guarantee. The Node SDK adapter only translates and forwards the service reply.

On 2026-11-29, `cmake --build build --target engine-test eos-mujoco-sim mujoco-core -j 4` and `ctest --test-dir build -R '^(engine-test|core-launch|smoke-rpc|smoke-rpc-navigation|strict-socket|strict-socket-navigation|strict-gripper|strict-stop-lane|strict-stop-lane-navigation|eos-node-plugin-v2)$' --output-on-failure` passed (10/10 tests). Core regression checks cover final-state result metadata, independence from later steps, rejection, and interruption. Direct RPC, strict socket, retry retention, Node SDK callback, and Stop checks passed. Complete output is under ignored `data/test/20261129-core-command-result/`.

On 2026-11-16, `ctest --test-dir build -R '^(core-launch|launcher-lifecycle|strict-socket|strict-socket-navigation)$' --output-on-failure` passed 4/4 tests, covering the direct core executable, developer launcher, and both managed native scenes. Complete output is under ignored `data/test/20261116-core-api-parity/ctest.log`.

Shared-clock verification passed six CTest cases covering the native engine, HTTP, node adapter, strict socket, gripper, and Stop lane. Run `ctest --test-dir build -R "^(dev-control|engine-test|strict-socket|strict-gripper|strict-stop-lane|eos-node-plugin-v2)$" --output-on-failure`. The RoboCasa worker checks passed 16 cases with `python3 tests/robocasaworker.py`. Logs are under `data/test/shared-control/`.

<a id="dev-http-and-websocket"></a>

## Dev HTTP and WebSocket

Native HTTP and managed node mode use the same core simulation clock, including the catch-up policy. Both report whether the engine accepted a command as well as its status.

`--launch-mode dev` starts a single HTTP listener on IPv4 loopback with WebSocket upgrades and a port selected by the OS by default. The mode rejects simulator, benchmark, and private socket options. HTTP `POST /v1/command` and text messages on `/v1/ws` both take the same JSON command. Commands use an object with `type` and `payload`. The payload is identical to the managed node input. Each connection returns one result per command. Requests are limited to 16 KiB and up to eight connections can be open concurrently.

Use `joint_position_command@v0.2` for absolute joint positions, `base_twist_command@v0.2` for a leased twist in `base_link` (1–1000 ms), and `gripper_binary_command@v0.2` for opening or closing. In `--launch-mode dev`, `gripper_position_command@v0.1` with `{"opening_percent": 0..100}` additionally sets a target opening percentage (same direction as the `opening` channel; 0 fully open, 100 fully closed, settling within ±4 pp). It is not yet an EOS graph datatype. The native arm accepts the standard `end_effector_pose_command@v0.1` for a complete end-effector pose. An absolute target uses `robot_base`. A relative target omits `frame_id` and applies the transform in the tool frame measured at command start. Position is in metres, its vector magnitude is limited to 2 m, and `orientation_quat_xyzw` is a unit quaternion.

```json
{
  "type": "end_effector_pose_command@v0.1",
  "payload": {
    "reference": "absolute",
    "frame_id": "robot_base",
    "position_m": [-0.33, 0.51, 0.43],
    "orientation_quat_xyzw": [0, 0, 0, 1]
  }
}
```

Core solves pose IK within the model's joint ranges and executes the resulting joint target. Joint commands succeed within 0.035 rad at every joint. Pose commands succeed when the simulated tool site is within 0.02 m of the requested position and 0.08 rad of the requested orientation. The solve may fail with `unreachable`, and a target that does not converge during the bounded simulation interval returns `timeout`. Base twist succeeds on committing the leased control. The gripper checks simulated travel or a detected grasp.

Command responses use `ok`, `accepted`, and `status` (`succeeded` or `failed`). Failures include `error.code` and `error.message`. A result from the engine includes simulation `timestamp_ns` and step `sequence`. HTTP returns 200 for a command result, including validation and execution failures. A bad media type returns 415. WebSocket returns the same command result as a JSON text message.

`GET /v1/observation/{device}` returns a `type` and typed `payload`. Native device IDs `base-0`, `arm-0`, `arm-pose`, `gripper-0`, and `cam-0` expose `base_state@v0.2`, `joint_state@v0.2`, `pose_state@v0.2`, `gripper_state@v0.2`, and `image_frame@v0.2` respectively, when available in the selected scene. The dev-only `obj-0` device exposes `object_pose_state@v0.1` with the live world `position_m` of every free-joint prop; it reads simulator body state on the local dev HTTP route only and is not an EOS/EGIA channel or benchmark truth. The managed EOS arm accepts the same joint and pose commands on its `command` and `pose` ports and publishes the tool pose on `end_effector_pose`.


Run `ctest --test-dir build -R "^(dev-control|launcher-lifecycle)$" --output-on-failure` to check joint motion, absolute and relative pose IK, rejection, typed observations, HTTP/WebSocket result parity, and dev-only launch and shutdown. Both checks passed on 2026-12-03 as part of the 13-test native regression run. Output is under ignored `data/test/native-dev-control/`.

<a id="legacy-simulator-rpc"></a>
## Legacy simulator RPC

<a id="owner-caller-and-admission"></a>
### Owner, caller, and admission

This package implements `eos.simulator.v1.SimulatorService` from [`proto/simulator.proto`](../../proto/simulator.proto). The EOS HAL is the caller on an owner-only local Unix gRPC socket selected by `--socket`; agents use EOS discovery and primitives. A direct launch can expose this listener. A managed `--managed-strict-socket` child rejects `--socket` and uses the [framed control interface](adapter.md). This retained v1 protobuf identity is independent of package and socket versions.

<a id="operations"></a>
### Operations

| RPC | Input | Output | Validation and failure |
| --- | --- | --- | --- |
| `Health` | `deviceId`: nonempty device ID, no default | `available`: boolean | Unknown or unavailable device yields `false`. |
| `Execute` | `deviceId` and exactly one `command` variant | `accepted`: boolean; `errorCode`: string on rejection | Unsupported device/command, nonfinite or out-of-range target, or unavailable engine rejects. EOS supplies a finite deadline. |
| `ReadTelemetry` | `deviceId`; `kind`: `ARM`, `BASE`, or `GRIPPER` for this profile | `available` and one typed `arm`, `base`, or `gripper` message | Mismatched kind/device or unavailable engine returns unavailable. |
| `ReadCameraFrame` | `deviceId` such as `cam-0` | `available`, `widthPx`, `heightPx`, `sourceTimestampNs`, `jpeg`, `state` | Unavailable renderer or wrong device returns unavailable. |

The profile supports base, arm, gripper, and camera. It does not advertise gimbal, microphone, speaker, or `arm.pick`. The protobuf defines more command and telemetry variants for shared EOS compatibility; definition alone does not make a capability available. Caller inputs have no implicit device default. Proto3 scalar omission uses protobuf zero values; EOS must validate requested capability and command before invoking this service.

| Field family | Type / unit | Meaning and compatibility |
| --- | --- | --- |
| `baseNavigateRelative.xM`, `yM`, `yawRad` | double / m, m, rad | Relative base target; finite and within the selected scene. |
| `baseNavigateRelative.footprintWidthM`, `footprintLengthM` | double / m | Positive robot footprint for collision checking. |
| `armMoveJ.positionsRad` | repeated double / rad | Six joint targets within model limits. |
| `armMoveL.positionM`, `orientationXyzw` | repeated double / m, unit quaternion | Three position values and four quaternion values. |
| `baseDrive.linearXMS`, `linearYMS`, `angularZRadS` | double / m/s, m/s, rad/s | Continuous base command; use the exact protobuf JSON spellings. |
| `gripperMove.close`, `forceN` | bool, double / —, N | Requested gripper state and force. |
| `arm`, `base`, `gripper` telemetry | typed protobuf / SI units | Current robot state; selected oneof matches the requested kind. |
| `CameraState.sequence`, `sceneRevision` | uint64 / steps, revision | Snapshot ordering; protobuf JSON encodes uint64 as strings. |

The exact field set, enum values, and protobuf JSON spelling are in `proto/simulator.proto`. The simulator and EOS copy at `../Island-eos/share/contracts/eos/external/simulator/simulator.proto` must change together.

<a id="examples-and-lifecycle"></a>
### Examples and lifecycle

A protobuf JSON command and result:

```json
{
  "deviceId": "base-0",
  "baseNavigateRelative": {
    "xM": 0.45,
    "yM": -1.3,
    "yawRad": 0.0,
    "footprintWidthM": 0.5,
    "footprintLengthM": 0.6
  }
}
```

```json
{
  "accepted": true
}
```

A mismatched command returns `{"accepted":false,"errorCode":"unsupported_device_command"}`. `ReadTelemetry` for the base sends `{"deviceId":"base-0","kind":"BASE"}`. A camera response carries JPEG bytes as base64 in protobuf JSON. Reset and scoring are outside this service. Stop or halt interrupts active work; a connection failure, deadline, or engine fault is an unsuccessful result or gRPC status error. EOS must not infer physical stop proof from this retained route.

## Scene loading and deterministic reset

The native catalog supports `pick-place` and `navigation`, identified by exactly one MJCF numeric profile marker: `eos_benchmark_pick_place_v1` or `eos_benchmark_navigation_v1`. Scene and asset paths must remain within the verified package. The catalog checks required camera, base, six-joint arm, and gripper elements before staging; the real MuJoCo loader remains the runtime compatibility check. `tools/catalog.py` owns the required element names and digest validation.

`SimEngine::Reset(seed)` clears MuJoCo state, derives bounded object and obstacle variants from deterministic integer seed mixing, restores base/arm/gripper targets, and clears episode accounting. Repeatability requires the same scene bytes, seed, dependency versions, and action sequence. Native fixtures use 2 ms physics timesteps; private evaluator Reset pauses real-time execution before bounded manual Step. Neither reset nor private scoring is exposed as an EOS hardware port. New scenes need a supported profile, deterministic reset, a defined success condition, source attribution and license review, real load/replay checks, and usable EOS-visible devices.
