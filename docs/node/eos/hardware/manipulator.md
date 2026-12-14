# hardware/manipulator group

[中文](../../../../docs_cn/node/eos/hardware/manipulator_cn.md), [command translation](../../../../src/plugin/node/command.cpp), [observation assembly](../../../../src/plugin/node/observation.cpp)

The manipulator node commands the arm and reports measured joint or tool state. In the `0.2.8` candidate, the native `arm` preset binds `eos.hardware.manipulator.device@v0.2` to `arm-0`. RoboCasa provides normalized Cartesian control through its `right-arm` preset.

## Ports

Commands go to the selected device. Measurements and correlated service replies have separate paths.

**`command`**. Optional input, `joint_position_command@v0.2`, `command`, RoboCasa `normalized_axes_command@v0.2`.\
Sends joint targets (native) or normalized Cartesian axes (RoboCasa).

**`pose`**. Optional input, `end_effector_pose_command@v0.1`, `command`.\
Sends an absolute or tool-relative end-effector target.

**`mode`**. Optional input (RoboCasa), `control_mode_command@v0.2`.\
Selects the controller mode.

**`observation`**. Optional output, `joint_state@v0.2`, `observation`, RoboCasa `pose_state@v0.2`.\
Publishes device measurements.

**`end_effector_pose`**. Optional output, `pose_state@v0.2`, `observation`.\
Publishes the tool pose from the joint-state sample.

**`receipt`**. Output declaration, `command_receipt@v0.2`, `event`.\
Declares the correlated service reply.

Live ports declare `in_process` transport, `event` delivery and `required:false`. Optional wiring does not make required fields in a submitted message optional.

The native `pose` input takes `end_effector_pose_command@v0.1`. It uses the same payload as dev HTTP and WebSocket, with absolute targets in `robot_base` and tool-relative transforms. The `end_effector_pose` output publishes `pose_state@v0.2` from the same simulation sample as joint state. The Dispatcher part selects either the joint or pose input for its binding.

## Types

Examples use protobuf text notation for payload fields. The owning contracts define their serialization.

**`command`**\
`joint_position_command@v0.2`, `isos` / `1.0`

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `joint_names` | six strings / — | Required, exactly matching the selected profile's six names and order; see example. |
| `position_rad` | six finite numbers / rad | Required corresponding absolute targets; absolute value ≤3.14 and within scene joint limits. |

These are absolute joint angles, not increments or end-effector coordinates. Speed, lease and `mode` fields are not accepted. This interface has no qualified joint-speed guarantee.

All input fields have no defaults; extra fields are rejected. This example is only the `command` payload. EOS supplies runtime identity outside it.

```textproto
joint_names: ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
position_rad: [0.1, -0.2, 0.1, 0.0, 0.0, 0.0]
```

RoboCasa, `normalized_axes_command@v0.2`, `isos` / `1.0`

Supply exactly the axes shown and an integer `lease_ms`. The axes are dimensionless and finite in [−1, 1].

```textproto
axes {
  dx: 0.2
  dy: 0
  dz: 0
  droll: 0
  dpitch: 0
  dyaw: 0
}
lease_ms: 100
```

**`pose`**\
`end_effector_pose_command@v0.1`, `isos` / `1.0`

Use three finite `position_m` components and four finite `orientation_quat_xyzw` components in xyzw order, with quaternion norm within 0.001 of 1. An `absolute` target requires `frame_id: "robot_base"`. A `relative` transform omits `frame_id` and uses the tool frame.

```textproto
reference: "absolute"
frame_id: "robot_base"
position_m: [0.4, 0, 0.5]
orientation_quat_xyzw: [0, 0, 0, 1]
```

**`mode`**\
`control_mode_command@v0.2`, `isos` / `1.0`

The payload contains a single string `mode`. With `"0"`, arm goals follow the achieved pose. With `"1"`, they follow the desired pose as the base moves. The selected controller must support mode selection.

```textproto
mode: "0"
```

**`observation`**\
`joint_state@v0.2`, `eos` / `0.2`

All fields are required, with no missing-value defaults; arrays correspond by index.

| Output payload field | Type / unit | Native meaning |
| --- | --- | --- |
| `sample` | object / — | Required source metadata described below. |
| `joint_names` | six strings / — | Required joint names in the same order as the command example. |
| `position_rad` | six finite numbers / rad | Required measured joint positions, not a copy of requested targets. |
| `velocity_rad_s` | six finite numbers / rad/s | Required measured joint velocities in matching order. |

`sample` has the following structure:

| Field | Type / unit | Native value or meaning |
| --- | --- | --- |
| `source_time_ns` | nonnegative integer / ns | Source simulation time, not wall-clock time. |
| `clock` | string / — | `simulation`. |
| `sequence` | nonnegative integer / — | Source physics-step sequence; repeated reads of the same state may retain it. |
| `frame_id` | string / — | `robot_base`. |

Illustrative payload values.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "robot_base"
}
joint_names: ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
position_rad: [0.1, -0.2, 0.1, 0, 0, 0]
velocity_rad_s: [0, 0, 0, 0, 0, 0]
```

RoboCasa, `pose_state@v0.2`, `eos` / `0.2`

Reports position in metres and a unit quaternion in xyzw order.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "robot_base"
}
position_m: [0.4, 0, 0.5]
orientation_xyzw: [0, 0, 0, 1]
```

**`end_effector_pose`**\
`pose_state@v0.2`, `eos` / `0.2`

Reports the measured tool position and unit xyzw quaternion in `robot_base`.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "robot_base"
}
position_m: [0.4, 0, 0.5]
orientation_xyzw: [0, 0, 0, 1]
```

**`receipt`**\
`command_receipt@v0.2`, —

EOS returns the correlated service reply through the Dispatcher. The declaration uses transport `none` and delivery `declaration`.

## Limits and safety

EOS admits device commands. Stop requires whole-robot proof, and missing or partial proof leaves the outcome unknown.

**`command`**\
Malformed or out-of-range input and unavailable services prevent successful execution.

**`pose`**\
The native preset caps the Euclidean norm of `position_m` at 2 m; scene joint ranges also apply. A valid target can still return `unreachable` when the solver finds no joint solution.

**`mode`**\
The Dispatcher selects either this input or the normalized axes input for its binding.

**`observation`**\
The native preset caps admission at 50 Hz and 65,536 bytes.

**`end_effector_pose`**\
The pose shares the joint observation sample.

**`receipt`**\
The host receives the command result. Stop uses a separate lifecycle proof.

The actuator ports use Dispatcher services. The receipt reports the command outcome. Use observations to verify measured state and the separate Stop result to verify stopping. A matched service rejection preserves the service error. Payload rejection before delivery or transport failure produces no successful adapter acknowledgment.

The RoboCasa worker retains up to 4,096 distinct command identities per generation. The native service has a 65,536-entry movement ledger per generation and a separate Stop ledger. At capacity, the service rejects new identities before execution. Identical retries can still return their retained result.

### Settings and availability

The native preset enables `joint_positions` and `end_effector_pose` with `movement.limits.max_joint_position_rad=3.14` and `max_end_effector_translation_m=2.0`. Loaded scene joint ranges also apply. The command example lists the preset's six `joint_names` in order. Native observations and absolute pose targets use `robot_base`. The RoboCasa preset enables `normalized_cartesian` with `max_velocity_lease_ms=1000`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

There are no extra user settings. The adapter requires `service_instance:"native"` and `device_id:"arm-0"`. Observations are bounded at 50 Hz and 65,536 bytes, not a guaranteed sampling rate. Commands require EOS Dispatcher admission; malformed/out-of-range input or an unavailable service prevents successful execution. Command replies and `observation` are separate; `command_result` is a host callback message, not an authored output port. Stop is a separate lifecycle operation; missing or partial proof remains `unknown`, and an acknowledgment is not Stop proof. See [runtime control](../../../core/adapter.md) for errors and stopping.

Exact packages through `0.2.7` retain old fields, metadata and `state` outputs; `0.2.8` graphs must select `observation` explicitly. This page does not imply candidate publication.

### RoboCasa differences

Type `eos.hardware.manipulator.normalized_cartesian@v0.2`; preset node `right-arm` uses `robocasa/arm/right-arm` in service `robocasa`.

`command` contains exactly `axes:{dx,dy,dz,droll,dpitch,dyaw}` and integer `lease_ms` (1–1000, bounded by selected limits). The axes scale translation increments and components of an axis-angle rotation vector. Each command executes one synchronous Gym step; a normalized command's lease must cover the actual timestep. The parts Dispatcher selects either `command` or `mode` for this hardware, without duplicate binding. Output is measured end-effector position and a unit `xyzw` quaternion in the selected controller frame. The preset uses `robot_base`. Discovery can use `robot_base` or `world`. Samples use the worker measurement clock, currently `simulation`.

## References

See the [group declaration](../../../../tools/node/eos/hardware/manipulator.py).
