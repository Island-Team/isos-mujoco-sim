# hardware/gripper group

[中文](../../../../docs_cn/node/eos/hardware/gripper_cn.md), [command translation](../../../../src/plugin/node/command.cpp), [observation assembly](../../../../src/plugin/node/observation.cpp)

The gripper node opens or closes the gripper and reports measured state. In the `0.2.8` candidate, `eos.hardware.gripper.binary@v0.2` serves both backends. The native `gripper` preset selects `gripper-0`.

## Ports

Commands go to the selected device. Measurements and correlated service replies have separate paths.

**`command`**. Optional input, `gripper_binary_command@v0.2`, `command`.\
Opens or closes the gripper.

**`observation`**. Optional output, `gripper_state@v0.2`, `observation`.\
Publishes device measurements.

**`receipt`**. Output declaration, `command_receipt@v0.2`, `event`.\
Declares the correlated service reply.

Live ports declare `in_process` transport, `event` delivery and `required:false`. Optional wiring does not make required fields in a submitted message optional.

## Types

Examples use protobuf text notation for payload fields. The owning contracts define their serialization.

**`command`**\
`gripper_binary_command@v0.2`, `isos` / `1.0`

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `action` | string / — | Required `open` or `close`. |

`close:true` and boolean `action` are rejected. There is no force or target-percentage input.

All input fields have no defaults; extra fields are rejected. This example is only the `command` payload. EOS supplies runtime identity outside it.

```textproto
action: "close"
```

**`observation`**\
`gripper_state@v0.2`, `eos` / `0.2`

All fields are required, with no missing-value defaults; arrays correspond by index.

| Output payload field | Type / unit | Native meaning |
| --- | --- | --- |
| `sample` | object / — | Required source metadata described below. |
| `channels` | array / — | Required; native output contains one channel. |
| `channels[0].name` | string / — | `opening`. |
| `channels[0].value` | finite number / % | Driver-joint percentage 0–100; larger means closer to closed in the current native implementation. |
| `channels[0].unit` | string / — | `%`. |

`sample` has the following structure:

| Field | Type / unit | Native value or meaning |
| --- | --- | --- |
| `source_time_ns` | nonnegative integer / ns | Source simulation time, not wall-clock time. |
| `clock` | string / — | `simulation`. |
| `sequence` | nonnegative integer / — | Source physics-step sequence; repeated reads of the same state may retain it. |
| `frame_id` | string / — | `gripper-0`. |

Illustrative payload values.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "gripper-0"
}
channels {
  name: "opening"
  value: 42.0
  unit: "%"
}
```

Despite its name, native `opening` does not mean 100 is fully open. It proves neither grasp success nor calibrated force.

**`receipt`**\
`command_receipt@v0.2`, —

EOS returns the correlated service reply through the Dispatcher. The declaration uses transport `none` and delivery `declaration`.

## Limits and safety

EOS admits device commands. Stop requires whole-robot proof, and missing or partial proof leaves the outcome unknown.

**`command`**\
Malformed or out-of-range input and unavailable services prevent successful execution.

**`observation`**\
The native preset caps admission at 50 Hz and 65,536 bytes.

**`receipt`**\
The host receives the command result. Stop uses a separate lifecycle proof.

The actuator ports use Dispatcher services. The receipt reports the command outcome. Use observations to verify measured state and the separate Stop result to verify stopping. A matched service rejection preserves the service error. Payload rejection before delivery or transport failure produces no successful adapter acknowledgment.

The RoboCasa worker retains up to 4,096 distinct command identities per generation. The native service has a 65,536-entry movement ledger per generation and a separate Stop ledger. At capacity, the service rejects new identities before execution. Identical retries can still return their retained result.

### Settings and availability

Both presets declare `movement.modes: ["binary"]` with an empty `movement.limits` object. The action accepts `open` and `close`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

There are no extra user settings. The adapter requires `service_instance:"native"` and `device_id:"gripper-0"`. Observations are bounded at 50 Hz and 65,536 bytes, not a guaranteed sampling rate. Commands require EOS Dispatcher admission; malformed/out-of-range input or an unavailable service prevents successful execution. Command replies and `observation` are separate; `command_result` is a host callback message, not an authored output port. Stop is a separate lifecycle operation; missing or partial proof remains `unknown`, and an acknowledgment is not Stop proof. See [runtime control](../../../core/adapter.md) for errors and stopping.

Exact packages through `0.2.7` retain old fields, metadata and `state` outputs; `0.2.8` graphs must select `observation` explicitly. This page does not imply candidate publication.

### RoboCasa differences

The same type's preset node `hand` uses `robocasa/gripper/right-gripper` in service `robocasa`, with the same ports and `action` format. The worker reports actual controller joint names and positions, in metres for slide joints or radians for hinges. The adapter accepts 1–32 distinct finite channels with names up to 64 bytes. Samples use the worker measurement clock, currently `simulation`. Position is joint-local. `sample.frame_id` follows the hardware profile, using `joint_local` in discovery and the device ID in the preset. Legacy worker replies can use the fallback names `left_finger` and `right_finger`.

## References

See the [group declaration](../../../../tools/node/eos/hardware/gripper.py).
