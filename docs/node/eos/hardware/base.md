# hardware/base group

[中文](../../../../docs_cn/node/eos/hardware/base_cn.md), [command translation](../../../../src/plugin/node/command.cpp), [observation assembly](../../../../src/plugin/node/observation.cpp)

The base node moves the mobile base and reports measured motion. In the `0.2.8` candidate, the native `drive` preset binds `eos.hardware.base.device@v0.2` to `base-0`. RoboCasa provides normalized and held-velocity inputs through its `mobile` preset.

## Ports

Commands go to the selected device. Measurements and correlated service replies have separate paths.

**`command`**. Optional input, `base_twist_command@v0.2`, `command`, RoboCasa `normalized_axes_command@v0.2`.\
Sends a velocity target (native) or normalized planar axes (RoboCasa).

**`twist`**. Optional input (RoboCasa), `base_twist_hold_command@v0.2`.\
Holds a body-frame velocity target for a lease.

**`observation`**. Optional output, `base_state@v0.2`, `observation`, RoboCasa `pose_state@v0.2`.\
Publishes device measurements.

**`receipt`**. Output declaration, `command_receipt@v0.2`, `event`.\
Declares the correlated service reply.

Live ports declare `in_process` transport, `event` delivery and `required:false`. Optional wiring does not make required fields in a submitted message optional.

## Types

Examples use protobuf text notation for payload fields. The owning contracts define their serialization.

**`command`**\
`base_twist_command@v0.2`, `isos` / `1.0`

| Field | Type / unit | Requirement and meaning |
| --- | --- | --- |
| `frame_id` | string / — | Required `base_link`; velocities use the body frame. |
| `vx_m_s`, `vy_m_s` | finite numbers / m/s | Required X/Y velocities; vector magnitude ≤1.0. |
| `yaw_rate_rad_s` | finite number / rad/s | Required yaw rate, absolute value ≤1.5. |
| `lease_ms` | integer / ms | Required 1–1000 command lifetime in simulation time. |

The command specifies velocity, not a target position. The example requests 0.2 m/s along X and 0.05 rad/s yaw for 100 ms of simulation time.

All input fields have no defaults; extra fields are rejected. This example is only the `command` payload. EOS supplies runtime identity outside it.

```textproto
frame_id: "base_link"
vx_m_s: 0.2
vy_m_s: 0.0
yaw_rate_rad_s: 0.05
lease_ms: 100
```

RoboCasa, `normalized_axes_command@v0.2`, `isos` / `1.0`

Supply exactly the axes shown and an integer `lease_ms`. The axes are dimensionless and finite in [−1, 1].

```textproto
axes {
  x: 0.2
  y: 0
  yaw: 0
}
lease_ms: 100
```

**`twist`**\
`base_twist_hold_command@v0.2`, `isos` / `1.0`

Uses the native velocity fields and makes `lease_ms` optional.

```textproto
frame_id: "base_link"
vx_m_s: 0.2
vy_m_s: 0
yaw_rate_rad_s: 0
```

**`observation`**\
`base_state@v0.2`, `eos` / `0.2`

All fields are required, with no missing-value defaults; arrays correspond by index.

| Output payload field | Type / unit | Native meaning |
| --- | --- | --- |
| `sample` | object / — | Required source metadata described below. |
| `x_m`, `y_m` | finite numbers / m | Required world-frame planar position. |
| `yaw_rad` | finite number / rad | Required world-frame planar heading. |
| `vx_m_s`, `vy_m_s` | finite numbers / m/s | Required body-frame measured linear velocities. |
| `yaw_rate_rad_s` | finite number / rad/s | Required measured yaw rate. |

`sample` has the following structure:

| Field | Type / unit | Native value or meaning |
| --- | --- | --- |
| `source_time_ns` | nonnegative integer / ns | Source simulation time, not wall-clock time. |
| `clock` | string / — | `simulation`. |
| `sequence` | nonnegative integer / — | Source physics-step sequence; repeated reads of the same state may retain it. |
| `frame_id` | string / — | `world`. |

Illustrative payload values.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 50
  frame_id: "world"
}
x_m: 0.1
y_m: 0.0
yaw_rad: 0.02
vx_m_s: 0.2
vy_m_s: 0.0
yaw_rate_rad_s: 0.05
```

Commands use `base_link`; observation pose uses `world`, while its linear velocity remains body-frame. Lease expiry uses simulation time, not a wall-clock watchdog or Stop proof.

RoboCasa, `pose_state@v0.2`, `eos` / `0.2`

Reports position in metres and a unit quaternion in xyzw order.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "world"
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

**`twist`**\
The RoboCasa adapter also offers `twist` with `base_twist_hold_command@v0.2`. Commands use `base_link` while pose observations remain world-relative. The qualified PandaOmron controller accepts a planar speed norm up to 1 m/s and absolute yaw rate up to 1.5 rad/s. The worker holds the target across ticks for the supplied lease. When omitted, the hardware uses its 1000 ms default, capped by the selected movement limit. The lease must cover the actual control step. RoboCasa held twist expires on the monotonic clock. A newer twist replaces it. Zero twist, expiry, or Stop clears the target. A normalized base command clears a held twist and applies for one step.

**`observation`**\
The native preset caps admission at 50 Hz and 65,536 bytes.

**`receipt`**\
The host receives the command result. Stop uses a separate lifecycle proof.

The actuator ports use Dispatcher services. The receipt reports the command outcome. Use observations to verify measured state and the separate Stop result to verify stopping. A matched service rejection preserves the service error. Payload rejection before delivery or transport failure produces no successful adapter acknowledgment.

The RoboCasa worker retains up to 4,096 distinct command identities per generation. The native service has a 65,536-entry movement ledger per generation and a separate Stop ledger. At capacity, the service rejects new identities before execution. Identical retries can still return their retained result.

### Settings and availability

The native preset enables `movement.modes: ["body_velocity"]` with limits `max_linear_m_s=1.0`, `max_angular_rad_s=1.5`, and `max_velocity_lease_ms=1000`. Native commands use `base_link`; observations use world coordinates. The RoboCasa preset enables `normalized_axes` with the same 1000 ms lease cap. For `twist`, select a controller with qualified `body_velocity` support, explicitly enable that mode, set its linear and angular limits, and configure `base_link` as the command frame. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

There are no extra user settings. The adapter requires `service_instance:"native"` and `device_id:"base-0"`. Observations are bounded at 50 Hz and 65,536 bytes, not a guaranteed sampling rate. Commands require EOS Dispatcher admission; malformed/out-of-range input or an unavailable service prevents successful execution. Command replies and `observation` are separate; `command_result` is a host callback message, not an authored output port. Stop is a separate lifecycle operation; missing or partial proof remains `unknown`, and an acknowledgment is not Stop proof. See [runtime control](../../../core/adapter.md) for errors and stopping.

Exact packages through `0.2.7` retain old fields, metadata and `state` outputs; `0.2.8` graphs must select `observation` explicitly. This page does not imply candidate publication.

### RoboCasa differences

Type `eos.hardware.base.normalized_axes@v0.2`; preset node `mobile` uses `robocasa/base/mobile-base` in service `robocasa`.

Input contains exactly `axes:{x,y,yaw}` and integer `lease_ms` (1–1000, bounded by selected limits). Axes are finite dimensionless controller inputs in `[-1,1]`, not metres or radians. Each command executes one synchronous Gym step; the lease must cover its actual timestep. Output is world-frame position and a unit `xyzw` quaternion with the worker's measurement clock (currently `simulation`); no velocity is fabricated.

## References

See the [group declaration](../../../../tools/node/eos/hardware/base.py).
