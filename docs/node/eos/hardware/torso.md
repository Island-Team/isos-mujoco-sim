# hardware/torso group

[中文](../../../../docs_cn/node/eos/hardware/torso_cn.md), [command translation](../../../../src/plugin/node/command.cpp), [observation assembly](../../../../src/plugin/node/observation.cpp)

The torso node controls the RoboCasa lift and reports its measured joint position. In the `0.2.8` candidate, the `lift` preset binds `eos.hardware.torso.normalized_axes@v0.2` to `robocasa/torso/torso`.

## Ports

An admitted lift command advances one Gym step. The observation reports the measured joint position.

**`command`**. Optional input, `normalized_axes_command@v0.2`.\
Sends the normalized lift axis.

**`observation`**. Optional output, `joint_channels@v0.1`.\
Publishes device measurements.

**`receipt`**. Output declaration, `command_receipt@v0.2`.\
Declares the correlated service reply.

Both live ports use `in_process` transport and `event` delivery. The receipt uses transport `none` and delivery `declaration`.

## Types

Examples use protobuf text notation for payload fields. The owning contracts define their serialization.

**`command`**

The optional `command` input uses `normalized_axes_command@v0.2`. The payload requires exactly `axes` and `lease_ms`. The axes object contains exactly one finite `lift` in `[-1,1]`; the lease is an integer from 1 to the selected limit (at most 1000 ms). There is no default, and unknown fields reject. These are dimensionless controller inputs. One accepted command executes one synchronous Gym step. Its lease must cover the actual control timestep or it rejects before motion; this bounds simulation time without advertising autonomous motion or a wall-clock watchdog. The port contract is `{owner:"isos",id:"normalized_axes_command@v0.2",version:"1.0"}`.

```textproto
axes {
  lift: 0.25
}
lease_ms: 100
```

**`observation`**

In this example, `lift_joint` stands for the joint name reported by the selected device. The `observation` output uses `joint_channels@v0.1`: the standard sample metadata plus `channels` containing actual joint `name`, finite `value`, and `unit` (`m` for prismatic or `rad` for hinge). It reads the selected controller's real joint position; absent or unsupported measurements remain unavailable. The port contract is `{owner:"eos",id:"joint_channels@v0.1",version:"0.1"}`. It shares the hardware profile observation rate and payload bounds. Position is joint-local. `sample.frame_id` follows the hardware profile. Discovery uses `joint_local`, as shown below, and the preset uses the device ID. Its private `command_result` acknowledgment is returned to the owner, outside graph routing.

```textproto
sample {
  source_time_ns: 100000000
  clock: "simulation"
  sequence: 5
  frame_id: "joint_local"
}
channels {
  name: "lift_joint"
  value: 0.12
  unit: "m"
}
```

**`receipt`**

`receipt: command_receipt@v0.2` declares the correlated service reply. The measured joint channels come from `observation`.

## Limits and safety

Stop closes admission and requires whole-robot proof.

**`command`**

The lease must cover the actual control timestep.

**`observation`**

Missing measurements remain unavailable.

**`receipt`**

The private acknowledgment goes to the host.

The actuator ports use Dispatcher services. The receipt reports the command outcome. Use observations to verify measured state and the separate Stop result to verify stopping. A matched service rejection preserves the service error. Payload rejection before delivery or transport failure produces no successful adapter acknowledgment.

The RoboCasa worker retains up to 4,096 distinct command identities per generation. At capacity, the service rejects new identities before execution. Identical retries can still return their retained result.

### Admission and compatibility

EOS validates the run, exact package and selected part before its Dispatcher releases a typed command. The plugin validates the standard payload again and maps it to the private service wire; it forwards no extra fields. Wrong frame, joint order, mode, payload, or unavailable service produces no successful acknowledgment. Commands carry owner-supplied run/revision and durable identity outside the payload. Stop closes admission and requires whole-robot proof; timeout or a missing proof remains unknown.

Exact pins through `0.2.7` retain their legacy plugin field names, contract metadata, and `state` outputs. The `0.2.8` candidate is a new package pin; saved graphs must select its `observation` outputs explicitly. The runtime owner keeps legacy translation for old metadata. Building or verifying the candidate does not publish or install a release.

### Carrier, settings, and availability

Preset `lift` selects `mujoco-v2` with `adapter.settings.service_instance="robocasa"` and `device_id="robocasa/torso/torso"`. The type has no additional `settings`. The preset enables `movement.modes: ["normalized_axes"]` and sets `movement.limits.max_velocity_lease_ms=1000`, `observation.max_rate_hz=50`, and `observation.max_payload_bytes=65536`. The plugin accepts 1–64 distinct finite measured channels. Channel names are at most 64 bytes. The preset uses `health_timing.poll_interval_ms=100` and `stale_after_ms=500`.

## References

See the [group declaration](../../../../tools/node/eos/hardware/torso.py). See the [adapter guide](../../../core/adapter.md) for runtime control.
