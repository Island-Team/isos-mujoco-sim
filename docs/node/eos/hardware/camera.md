<a id="eos-camera-node"></a>
# hardware/camera group

[Interface index](../../README.md) · [Runtime control](../../../core/adapter.md) · [中文](../../../../docs_cn/node/eos/hardware/camera_cn.md)

The camera outputs images of the selected simulation scene. This reference describes the source `0.2.8` candidate: type `eos.hardware.camera.device@v0.2`; native preset `front` uses device `cam-0` in service `native` and outputs JPEG.

<a id="native-interface-walkthrough"></a>
<a id="ports-and-frames"></a>
## Inputs and outputs

| Direction | Port | Data type | Data class | Contract owner / version |
| --- | --- | --- | --- | --- |
| Input | `control` | `camera_control@v0.1` | `event` | `isos` / `0.1` |
| Output | `frame` | `image_frame@v0.2` | `image` | `eos` / `0.2` |

Both ports declare `in_process` transport, `event` delivery and `required:false`. `control` need not be connected to receive frames. It changes only the spectator view, not the robot.

## Input payload

The [IsOS camera-control schema](https://github.com/Island-Team/isos-p/blob/master/contract/schemas/node/camera_control.v0.1.schema.json) owns the fields. There are no defaults; extra fields are rejected.

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `operation` | string / — | Required `acquire`, `pose` or `release`: obtain control, update view or release control. |
| `session_id` | string / — | Required 1–128 letters, digits, `_` or `-`; identifies the control session. |
| `sequence` | integer / — | Required session ordering integer; use 0–9007199254740991 on this route. |
| `position` | three numbers / m | Required for `pose`; world `[x,y,z]`, each finite and within ±1000. |
| `yaw_deg` | number / degrees | Required for `pose`; node schema range −360 to 360. Zero faces +X, positive turns toward +Y. |
| `pitch_deg` | number / degrees | Required for `pose`; −89 to 89, positive looks up. |

Input example (payload only; the session must first `acquire` control before sending `pose`, then `release` it when finished):

```json
{
  "operation": "pose",
  "session_id": "camera_review",
  "sequence": 1,
  "position": [
    2.0,
    1.0,
    1.5
  ],
  "yaw_deg": -135,
  "pitch_deg": -20
}
```

## Output payload

All fields below are required; `sample` is a nested object.

| Field | Type / unit | Native output meaning |
| --- | --- | --- |
| `width_px`, `height_px` | positive integers / px | Actual rendered dimensions. |
| `encoding` | string / — | `jpeg`. |
| `data` | string / — | Base64-encoded JPEG bytes. Decode Base64 before decoding the JPEG. |
| `sample.source_time_ns` | nonnegative integer / ns | Source simulation time, not a host wall-clock timestamp. |
| `sample.clock` | string / — | `simulation`. |
| `sample.sequence` | nonnegative integer / — | Starts at 1 for a new camera instance, increments after accepted publication. Not a physics-step or pixel-change counter. |
| `sample.frame_id` | string / — | `cam-0` for this native output. |

Output event example: outer `port` identifies the output and `payload` holds its data. The truncated `data` cannot be decoded into a real image.

```json
{
  "port": "frame",
  "payload": {
    "sample": {
      "source_time_ns": 100000000,
      "sequence": 4,
      "clock": "simulation",
      "frame_id": "cam-0"
    },
    "width_px": 1280,
    "height_px": 720,
    "encoding": "jpeg",
    "data": "/9j/4AAQ"
  }
}
```

<a id="carrier-settings-and-availability"></a>
<a id="current-028-camera-node-settings"></a>
## Settings and limits

| Setting | Type / unit | Default | Accepted range / absence |
| --- | --- | --- | --- |
| `camera_width` | integer / px | 1280 | 64–2048; must be explicit in the saved service inputs. |
| `camera_height` | integer / px | 720 | 64–2048; must be explicit in the saved service inputs. |
| `jpeg_quality` | integer / — | 80 | 1–100; optional, default used when absent. |
| `capture_frequency_hz` | integer / Hz | 30 | 1–60; optional, default used when absent. Native observation admission remains bounded by its 30 Hz profile. |

Apply and Run again after changes. Current camera presets default `observation.max_payload_bytes` to 4 MiB for the complete serialized output. Registration capability ceilings are 12,582,912 bytes for native and 20 MiB for RoboCasa, not default output budgets. Configured frequency does not guarantee actual frame rate; native observation admission is capped at 30 Hz.

The preset uses adapter `mujoco-v2`. Set `adapter.settings.service_instance` to `native` or `robocasa` and select the device through `device_id` or the graph's `hardware_id`. The preset assigns `observation.max_rate_hz=30`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

<a id="readiness-and-failure"></a>
Unavailable service/rendering, invalid frame data or oversized output fails observation. Stop quiesces camera callbacks; it does not prove robot motion has stopped.

## RoboCasa differences

The same node type has the following preset devices. The current adapter outputs JPEG with `sample.clock:"simulation"` using the settings above. Internal RGB8-to-JPEG conversion does not change the node payload.

| Preset reference | Device ID | View |
| --- | --- | --- |
| `left` | `robocasa/camera/agentview-left` | Left agent view |
| `right` | `robocasa/camera/agentview-right` | Right agent view |
| `wrist` | `robocasa/camera/eye-in-hand` | Wrist agent view |
| `free` | `robocasa/camera/free` | Free spectator view |

Only the free spectator camera accepts `control`; agent cameras are read-only. `sample.frame_id` is the selected device ID; image rows run top to bottom. Re-reading cached images does not prove image updates; increasing sequence records delivery only. Images exclude task text, rewards and success truth. Shared package config does not override per-node settings; see [start](../../../start.md) for capture/display diagnosis.

## References

[Group declaration](../../../../tools/node/eos/hardware/camera.py) · [Payload validation and output assembly](../../../../src/plugin/node/observation.cpp) · [Service behavior and Stop](../../../core/adapter.md)
