<a id="eos-manipulator-nodes"></a>
# hardware/manipulator group

[Interface index](../../README.md) · [Runtime control](../../../core/adapter.md) · [中文](../../../../docs_cn/node/eos/hardware/manipulator_cn.md)

This reference describes the source `0.2.8` candidate's native manipulator interface. Type `eos.hardware.manipulator.device@v0.2`; preset node `arm` controls device `arm-0` in service `native`.

<a id="native-interface-walkthrough"></a>
<a id="ports-and-values"></a>
## Inputs and outputs

| Direction | Port | Data type | Data class | Contract owner / version |
| --- | --- | --- | --- | --- |
| Input | `command` | `joint_position_command@v0.2` | `command` | `isos` / `1.0` |
| Output | `observation` | `joint_state@v0.2` | `observation` | `eos` / `0.2` |

Both ports declare `in_process` transport, `event` delivery and `required:false`. Optional wiring does not make required fields in a submitted message optional.

The native `pose` input takes `end_effector_pose_command@v0.1`. It uses the same payload as dev HTTP and WebSocket, with absolute targets in `robot_base` and tool-relative transforms. The `end_effector_pose` output publishes `pose_state@v0.2` from the same simulation sample as joint state. The Dispatcher part selects either the joint or pose input for its binding.

The RoboCasa node has `command: normalized_axes_command@v0.2`, `mode: control_mode_command@v0.2`, and `observation: pose_state@v0.2`. Its command requires exactly six `axes` names (`dx`, `dy`, `dz`, `droll`, `dpitch`, `dyaw`), finite values in `[-1,1]`, and integer `lease_ms` in 1–1000 bounded by the selected limit. These are dimensionless controller inputs. Its mode payload is exactly `{"mode":"0"}` or `{"mode":"1"}`. Each command executes one synchronous Gym step. A normalized command’s lease must cover the actual control timestep or it rejects before motion; this bounds simulation time and does not promise a wall-clock watchdog. Observation reports end-effector position and a unit `xyzw` quaternion in `robot_base` with the worker's measurement clock (currently `simulation`); no joint state is fabricated.

## Input payload

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `joint_names` | six strings / — | Required, exactly matching the selected profile's six names and order; see example. |
| `position_rad` | six finite numbers / rad | Required corresponding absolute targets; absolute value ≤3.14 and within scene joint limits. |

These are absolute joint angles, not increments or end-effector coordinates. Speed, lease and `mode` fields are not accepted. This interface has no qualified joint-speed guarantee.

All input fields have no defaults; extra fields are rejected. This example is only the `command` payload. EOS supplies runtime identity outside it.

<a id="command-payload-example"></a>
```json
{
  "joint_names": [
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint"
  ],
  "position_rad": [
    0.1,
    -0.2,
    0.1,
    0.0,
    0.0,
    0.0
  ]
}
```

## Output payload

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

Output event example: `port` identifies the port; `payload` holds data. These values are not a promised result of the input example.

```json
{
  "port": "observation",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "clock": "simulation",
      "sequence": 50,
      "frame_id": "robot_base"
    },
    "joint_names": [
      "shoulder_pan_joint",
      "shoulder_lift_joint",
      "elbow_joint",
      "wrist_1_joint",
      "wrist_2_joint",
      "wrist_3_joint"
    ],
    "position_rad": [
      0.1,
      -0.2,
      0.1,
      0,
      0,
      0
    ],
    "velocity_rad_s": [
      0,
      0,
      0,
      0,
      0,
      0
    ]
  }
}
```

<a id="carrier-settings-and-availability"></a>
<a id="admission-lifecycle-and-compatibility"></a>
## Usage limits

The native preset enables `joint_positions` and `end_effector_pose` with `movement.limits.max_joint_position_rad=3.14` and `max_end_effector_translation_m=2.0`. Loaded scene joint ranges also apply. The command example lists the preset's six `joint_names` in order. Its `frame_id` is `robot_base`. The RoboCasa preset enables `normalized_cartesian` with `max_velocity_lease_ms=1000`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

There are no extra user settings. The adapter requires `service_instance:"native"` and `device_id:"arm-0"`. Observations are bounded at 50 Hz and 65,536 bytes, not a guaranteed sampling rate. Commands require EOS Dispatcher admission; malformed/out-of-range input or an unavailable service prevents successful execution. Command replies and `observation` are separate; `command_result` is a host callback message, not an authored output port. Stop is a separate lifecycle operation; missing or partial proof remains `unknown`, and an acknowledgment is not Stop proof. See [runtime control](../../../core/adapter.md) for errors and stopping.

Exact packages through `0.2.7` retain old fields, metadata and `state` outputs; `0.2.8` graphs must select `observation` explicitly. This page does not imply candidate publication.

## RoboCasa differences

Type `eos.hardware.manipulator.normalized_cartesian@v0.2`; preset node `right-arm` uses `robocasa/arm/right-arm` in service `robocasa`.

| Direction | Port | Data type |
| --- | --- | --- |
| Input | `command` | `normalized_axes_command@v0.2` |
| Input | `mode` | `control_mode_command@v0.2` |
| Output | `observation` | `pose_state@v0.2` |

`command` contains exactly `axes:{dx,dy,dz,droll,dpitch,dyaw}` and integer `lease_ms` (1–1000, bounded by selected limits). Axes are finite dimensionless inputs in `[-1,1]`. The `mode` payload is exactly `{"mode":"0"}` or `{"mode":"1"}`. Each command executes one synchronous Gym step; a normalized command's lease must cover the actual timestep. The parts Dispatcher selects either `command` or `mode` for this hardware, without duplicate binding. Output is end-effector position and a unit `xyzw` quaternion in `robot_base`, with the worker's measurement clock (currently `simulation`); no joint state is fabricated.

## References

[Ports, settings and presets](../../../../tools/nodes.py) · [Command translation](../../../../src/plugin/node/command.cpp) · [Observation assembly](../../../../src/plugin/node/observation.cpp) · [Service behavior and Stop](../../../core/adapter.md)
