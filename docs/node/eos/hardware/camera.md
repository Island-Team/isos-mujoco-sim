# hardware/camera group

[中文](../../../../docs_cn/node/eos/hardware/camera_cn.md), [frame output implementation](../../../../src/plugin/node/observation.cpp)

The `eos.hardware.camera.device@v0.2` capture node publishes frames. The separate `eos.hardware.camera.control@v0.2` node accepts spectator pose intent. The native presets select `cam-0`; RoboCasa permits control of the free camera only.

## Ports

Capture and control can each run alone. To combine them, select the same verified package service and device identity for both nodes.

**`control`**. Optional Unix socket input on the control node, `camera_control@v0.1`, `event`.\
Acquires, updates, or releases a spectator-view session.

**`frame`**. Optional in-process output on the capture node, `image_frame@v0.2`, `image`.\
Publishes image data and sample metadata.

A control update changes the spectator pose and invalidates any retained private capture. The control callback does not render a frame or move the robot.

## Types

Examples use protobuf text notation for payload fields. The owning contracts define their serialization.

**`control`**\
`camera_control@v0.1`, `isos` / `0.1`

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

```textproto
operation: "pose"
session_id: "camera_review"
sequence: 1
position: [2.0, 1.0, 1.5]
yaw_deg: -135
pitch_deg: -20
```

**`frame`**\
`image_frame@v0.2`, `eos` / `0.2`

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

The example contains truncated image data.

```textproto
sample {
  source_time_ns: 100000000
  sequence: 4
  clock: "simulation"
  frame_id: "cam-0"
}
width_px: 1280
height_px: 720
encoding: "jpeg"
data: "/9j/4AAQ"
```

## Limits and safety

Stop quiesces camera callbacks. Whole-robot motion requires separate Stop proof.

**`control`**\
Native `cam-0` and the RoboCasa free camera accept control. The EOS camera owner admits one session at a time and checks sequence and Stop. View updates leave physics unchanged.

**`frame`**\
In JPEG mode, if a RoboCasa frame exceeds the serialized payload budget, the adapter re-encodes the same RGB8 sample at progressively lower JPEG quality. The resolution and sample metadata stay the same. After delivering a reduced-quality frame, the adapter writes a `jpeg_quality_reduced` warning to the package logs with the frame sequence and both JPEG quality values. Warnings are limited to one per camera instance every 30 seconds. Observation fails if the frame still exceeds the budget at minimum quality, the input frame is invalid, or rendering is unavailable. An oversized native JPEG fails observation.

The camera owner returns a correlated pose on the control route. The independent `frame` stream carries images. Use the control result to confirm a view update.

### Settings and availability

| Setting | Type / unit | Default | Accepted range / absence |
| --- | --- | --- | --- |
| `camera_width` | integer / px | 1280 | 64–2048; must be explicit in the saved service inputs. |
| `camera_height` | integer / px | 720 | 64–2048; must be explicit in the saved service inputs. |
| `frame_encoding` | string / — | JPEG (`jpeg`) | RoboCasa accepts `jpeg` or `rgb8`. The native camera requires `jpeg`. |
| `jpeg_quality` | integer / — | 80 | 1–100; optional, default used when absent. |
| `capture_frequency_hz` | integer / Hz | 30 | 1–60; optional, default used when absent. Native observation admission remains bounded by its 30 Hz profile. |

Apply and Run again after changes. Camera presets use their registered ceilings for the complete serialized output, 12,582,912 bytes for native and 20 MiB for RoboCasa. A hardware profile can select a smaller budget. Configured frequency does not guarantee actual frame rate; native observation admission is capped at 30 Hz.

The preset uses adapter `mujoco-v2`. Set `adapter.settings.service_instance` to `native` or `robocasa` and select the device through `device_id` or the graph's `hardware_id`. The preset assigns `observation.max_rate_hz=30`. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

Unavailable service/rendering, invalid frame data or oversized output fails observation. Stop quiesces camera callbacks; it does not prove robot motion has stopped.

**Managed RoboCasa capture.** The current v2 adapter starts capture on the first poll and can return successfully without a frame while capture is pending. Each poll delivers at most one completed frame. The sample retains its original source time. See [capture scheduling and Stop](../../../core/adapter.md#managed-robocasa-capture).

### RoboCasa differences

The same node type has the following preset devices. The adapter publishes the configured encoding with `sample.clock:"simulation"`. RGB8 mode publishes the exact packed RGB bytes in the image contract. It fails observation if the frame exceeds its payload budget. JPEG quality applies only in JPEG mode.

| Preset reference | Device ID | View |
| --- | --- | --- |
| `left` | `robocasa/camera/agentview-left` | Left agent view |
| `right` | `robocasa/camera/agentview-right` | Right agent view |
| `wrist` | `robocasa/camera/eye-in-hand` | Wrist agent view |
| `free` | `robocasa/camera/free` | Free spectator view |

Agent cameras are read-only. Image rows run top to bottom. `sample.frame_id` follows the configured profile frame, which is the device ID in these presets. Re-reading cached images does not prove image updates; increasing sequence records delivery only. Images exclude task text, rewards and success truth. Shared package config does not override per-node settings; see [start](../../../start.md) for capture/display diagnosis.

With the plugin built, run `ctest --test-dir <build> --output-on-failure -R "eos-node-plugin-rgb|native-camera-size"`. Both checks passed, including RoboCasa quality recovery under a reduced payload budget.

## References

See the [group declaration](../../../../tools/node/eos/hardware/camera.py). See the [adapter guide](../../../core/adapter.md) for runtime control.
