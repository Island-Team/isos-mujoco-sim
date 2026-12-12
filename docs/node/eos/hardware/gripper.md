<a id="eos-gripper-node"></a>
# hardware/gripper group

[Interface index](../../README.md) · [Runtime control](../../../core/adapter.md) · [中文](../../../../docs_cn/node/eos/hardware/gripper_cn.md)

This reference describes the source `0.2.8` candidate's native gripper interface. Type `eos.hardware.gripper.binary@v0.2`; preset node `gripper` controls device `gripper-0` in service `native`.

<a id="native-interface-walkthrough"></a>
<a id="ports-and-values"></a>
## Inputs and outputs

| Direction | Port | Data type | Data class | Contract owner / version |
| --- | --- | --- | --- | --- |
| Input | `command` | `gripper_binary_command@v0.2` | `command` | `isos` / `1.0` |
| Output | `observation` | `gripper_state@v0.2` | `observation` | `eos` / `0.2` |
| Output | `receipt` | `command_receipt@v0.2` | `event` | — |

The receipt port declares the type of the correlated service reply.

Live ports declare `in_process` transport, `event` delivery and `required:false`. Optional wiring does not make required fields in a submitted message optional.

## Input payload

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `action` | string / — | Required `open` or `close`. |

`close:true` and boolean `action` are rejected. There is no force or target-percentage input.

All input fields have no defaults; extra fields are rejected. This example is only the `command` payload. EOS supplies runtime identity outside it.

<a id="command-payload-example"></a>
```json
{
  "action": "close"
}
```

## Output payload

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

Output event example: `port` identifies the port; `payload` holds data. These values are not a promised result of the input example.

```json
{
  "port": "observation",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "clock": "simulation",
      "sequence": 50,
      "frame_id": "gripper-0"
    },
    "channels": [
      {
        "name": "opening",
        "value": 42.0,
        "unit": "%"
      }
    ]
  }
}
```

Despite its name, native `opening` does not mean 100 is fully open. It proves neither grasp success nor calibrated force.

<a id="carrier-settings-and-availability"></a>
<a id="admission-lifecycle-and-compatibility"></a>
## Usage limits

Both presets declare `movement.modes: ["binary"]` with an empty `movement.limits` object. The action accepts `open` and `close`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

There are no extra user settings. The adapter requires `service_instance:"native"` and `device_id:"gripper-0"`. Observations are bounded at 50 Hz and 65,536 bytes, not a guaranteed sampling rate. Commands require EOS Dispatcher admission; malformed/out-of-range input or an unavailable service prevents successful execution. Command replies and `observation` are separate; `command_result` is a host callback message, not an authored output port. Stop is a separate lifecycle operation; missing or partial proof remains `unknown`, and an acknowledgment is not Stop proof. See [runtime control](../../../core/adapter.md) for errors and stopping.

Exact packages through `0.2.7` retain old fields, metadata and `state` outputs; `0.2.8` graphs must select `observation` explicitly. This page does not imply candidate publication.

## RoboCasa differences

The same type's preset node `hand` uses `robocasa/gripper/right-gripper` in service `robocasa`, with the same ports and `action` format. Observation channels are `left_finger` and `right_finger`, measuring slide-joint positions in metres with the worker's measurement clock (currently `simulation`). They are not native gripper percentages.


## References

[Group declaration](../../../../tools/node/eos/hardware/gripper.py) · [Command translation](../../../../src/plugin/node/command.cpp) · [Observation assembly](../../../../src/plugin/node/observation.cpp) · [Service behavior and Stop](../../../core/adapter.md)
