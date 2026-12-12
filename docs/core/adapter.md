# EOS adapter and private service control

[中文](../../docs_cn/core/adapter_cn.md) · [Docs](../README.md)

EOS loads the verified C++20 `isos_node_v2` adapter and binds each node to an IsOS-selected service and device. IsOS owns service configuration, launch, output capture, and child supervision; EOS owns Dispatcher admission, device health, and Stop proof. Native and RoboCasa endpoints remain isolated. Node ports and payloads belong to [node groups](../node/README.md); the sections below own private framing, fields, errors, and lifecycle.

<a id="mujoco-owned-simulator-socket-contract"></a>
## MuJoCo-owned simulator socket contract

The v0.2.1 native hardware extension adds `gripper_observe` (`opening_percent` in `[0,100]`) and `gripper_move` (`close:bool`, `command_id`, `generation_id`, `stop_epoch`). Managed Stop now reports `gripper_stop` separately alongside `base_stop` and `arm_stop`; all three must be `stopped` for successful actuator proof. See the [full hardware package contract](../package.md). Existing wire version `2.0.0` and framing remain unchanged.

**Ownership, identity and status.** This package owns the simulator socket protocol; EOS owns the client adapter and Stop classification; IsOS owns selected package-service child supervision. Historical EOS-owned process launches are recorded in [changelog](../changelog.md). The existing wire protocol is `2.0.0`; its number is a compatibility identity and does not set the package or graph release version. The simulator implements the framed Unix socket and operations below. R05 managed mode enforces `node` device identity, `command_id` deduplication and stable errors. The R06 `strict-stop-v1` owner implementation passed independent design and implementation review and merged through [PR #21](https://github.com/Island-Team/isos-mujoco-sim/pull/21); the scoped cross-owner replay passed, while broader R06 qualification remains open. EOS is the sole robot-side caller through the verified package `mujoco-v2` adapter; EGIA and IsosUI call EOS, never this socket. Benchmark RPC is separate and evaluator-only. The old gRPC simulator socket is documented as a retained legacy side chain in [simulator.md](native.md).

<a id="frame-and-common-fields"></a>
### Frame and common fields

The socket is an owner-only Unix stream (`0600`) under a private runtime directory. Each frame is `u32_le metadata_bytes | u32_le payload_bytes | UTF-8 JSON metadata | binary payload`; metadata is `1..65536` bytes and payload is `0..8388608` bytes. Requests have no binary payload. A malformed or oversized frame may close without response. A successful camera response carries JPEG bytes; other responses carry no binary payload. One connection currently handles one request. Strict mode keeps this framing unchanged and adds semantic validation only.

**R05 managed mode:** IsOS launches the selected verified native service with `--managed-strict-socket` from its package declaration; the authored graph has no mode switch. The flag requires `--v2-socket` and rejects `--socket` and `--benchmark-socket`: neither the historical `eos.simulator.v1.SimulatorService` actuator listener nor the benchmark reset/step listener may exist in this managed child. This leaves EOS Dispatcher as the only actuator route. A separate trusted evaluator may use a direct launch outside the managed deployment. A direct launch without the flag retains the present `2.0.0` framing and optional/ignored `node` and `command_id` behavior, including the historical gRPC and benchmark sockets. It is the legacy socket mode and cannot satisfy readiness for an applied IsOS graph. This is a launch policy, not a new wire identity. Incompatible future framing or direct-launch changes require a new protocol identity.

In strict mode a successful `health` response includes `features:["strict-socket-v1"]` and `accepted:true`; direct legacy mode has no `strict-socket-v1` feature. Camera health also probes a real render and returns `device_unavailable` without that feature if EGL or JPEG rendering fails. EOS checks the version, echoed request ID, `ok`, `accepted` and exact feature before declaring the backend or any MuJoCo adapter ready. Merely connecting to the socket is insufficient. A missing, malformed or contradictory feature fails readiness, and IsOS terminates and reaps the unready service. The child never claims this feature until all strict checks and legacy-listener suppression are active.

The managed child compiles stable device IDs and scene support from the package-owned P02 catalog in `tools/catalog.py`, then matches the device to the profile of the loaded MuJoCo model. The model supplies the six named joint ranges. IsOS supplies the verified scene path; EOS checks the applied graph's selected device mapping; the child cannot infer an authored graph path from a socket request.

| Field | Type / unit | Purpose and owner | Default / validation / compatibility |
| --- | --- | --- | --- |
| `version` | string | Simulator wire identity in every request/response | Required `"2.0.0"`; reject another value, retain the ID for existing callers. |
| `id` | nonempty string / — | Caller correlation ID, echoed in response | Required; strict mode accepts 1..128 UTF-8 bytes, matching EOS Dispatcher IDs; legacy direct mode retains its existing nonempty-string behavior. |
| `node` | nonempty string / simulator device ID | EOS adapter sends `adapter.settings.simulator_node` (`cam-0`, `base-0`, or `arm-0`) | Legacy direct mode ignores it; strict mode requires the exact device ID present in the selected scene's verified catalog and the operation's device kind. EOS separately verifies graph node, kind, selected scene and package pin before sending. |
| `op` | enum string | Requested operation | Required; values in table below, unknown value returns an error. |
| `command_id` | nonempty string / — | Dispatcher admission identity for motion and stop | Legacy direct mode ignores it; strict mode requires 1..128 UTF-8 bytes for movement/stop, matching EOS Dispatcher IDs and deduplicates per node. It is absent for health, observation and capture. Legacy direct mode retains ignored behavior. |
| `ok` | bool | Response success | Returned by simulator; false includes `error.message`. |
| `error.message` | string | Human-readable failure | Present on `ok:false`; strict mode also returns stable `error.code`, additive for old readers. |
| `error.code` | string enum / — | Stable strict-mode failure identity | Added only on `ok:false` where a bounded request was parsed; values and precedence are below. Old readers continue to use `error.message`. |
| `features` | string array / — | Health capability proof | Strict `health` success contains the required feature `strict-socket-v1`; additional future feature names may appear. Legacy health omits it. EOS requires the exact member. |
| `timestamp_ns` | finite number / simulated ns | Snapshot or frame time | Response; no caller default. Values are JSON numbers today, so consumers must not assume exact integer precision beyond the safe range. |
| `sequence` | nonnegative number / physics steps | Snapshot ordering | Response; nondecreasing within one simulator run. |
| `accepted` | bool | Operation-level admission/result | Response for health and motion/stop; `ok:false` wins if both occur. |

All numeric motion inputs must be JSON numbers and finite after parsing. Strict base components lie within the engine's current limits: `linear_x_m_s` and `linear_y_m_s` in `[-1,1]`, `angular_z_rad_s` in `[-1.5,1.5]`, and `valid_for_ms` in `(0,5000]`; the scene may impose tighter limits. Every manipulator element must lie within the loaded model's named joint range. EOS checks graph identity, settings, device class, bounds, deadline and Dispatcher admission before calling the socket; the simulator independently checks actual scene capability. Unknown optional response fields are ignored by old readers. A strict error uses `{"ok":false,"error":{"code":"unsupported_operation","message":"unsupported operation"}}`; legacy readers still use `error.message`.

Strict validation is ordered: frame bounds/JSON parsing, wire version and bounded `id`, known `op`, exact `node` and kind, required `command_id`, typed finite fields and scene limits, then idempotency and engine release. The first failed check determines the stable code: `invalid_request`, `unsupported_version`, `unsupported_operation`, `node_mismatch`, `invalid_command_id`, `invalid_movement`, `out_of_range`, `command_id_conflict`, `command_in_progress`, `command_capacity`, or `device_unavailable`. A malformed, short or oversized frame may close without response because its `id` is untrusted. `ok:false` always wins over `accepted`; it never communicates physical completion. A bounded response echoes the parsed request `id` and has no binary payload.

For strict motion and `stop`, atomically reserve `(node,command_id)` before an engine call. Its fingerprint is the operation and canonical typed values: numeric JSON spellings with equal parsed `f64` values are identical, including `-0` and `0`; array order is significant. Request `id` is transport correlation, not part of this fingerprint. An identical duplicate returns the stored operation result, including the original `timestamp_ns` and `sequence`, with only its own echoed request `id` changed; it does not release again. A different fingerprint under the same live key returns `command_id_conflict`. A concurrent identical duplicate may await the original within a bounded request deadline or return `command_in_progress`; it never executes twice. A release with no known result is stored as uncertain and never reported as accepted success. Retain every key, fingerprint and terminal/uncertain result for the entire child generation; no time expiry or eviction can permit same-child replay. Bound the movement table to 65,536 entries and reserve a separate 4,096-entry stop table so movement saturation cannot consume stop capacity. At capacity, return `command_capacity` before release and report an actionable fault; an exhausted stop table also rejects a new stop identity and requires EOS to record unknown stop and escalate under R06. This process-local dedup does not replace the EOS durable Dispatcher journal: after a child restart, EOS must never automatically retry a released command whose outcome was uncertain.

<a id="operations"></a>
### Operations

The isolated RoboCasa worker uses a separate private socket with the same eight-byte length header. Its camera `observe` reply carries `width_px` and `height_px` metadata plus exactly `width_px × height_px × 3` RGB8 payload bytes (64–2048 pixels per dimension); other RoboCasa observations remain JSON metadata. The table below describes the native MuJoCo strict socket, whose `camera_capture` payload is JPEG.

| `op` | Additional request fields (type / unit) | Success fields (type / unit) | Validation and effect |
| --- | --- | --- | --- |
| `health` | none | `accepted: bool`; strict mode also `features:["strict-socket-v1"]` | Reports live engine availability; strict mode matches `node` to an available scene device. EOS probes each declared device before publishing readiness. |
| `camera_capture` | none | `format:"jpeg"`, `rgb_length:u32` bytes, `depth_available:false`, `width_px:u32`, `height_px:u32`, JPEG payload | Frame length equals `rgb_length`; strict mode verifies camera node and bounded dimensions. |
| `base_observe` | none | `position_m:[f64;2]` m, `linear_velocity_m_s:[f64;2]` m/s, `yaw_rad:f64` rad, `angular_velocity_rad_s:f64` rad/s | Strict mode verifies base node; values are a consistent engine snapshot. |
| `base_move` | `linear_x_m_s:f64` m/s, `linear_y_m_s:f64` m/s, `angular_z_rad_s:f64` rad/s, `valid_for_ms:f64` ms, `command_id:string` | `accepted:bool` | `valid_for_ms` in `(0,5000]`; scene limits apply, then base lease expires to stop. Strict mode deduplicates the ID. |
| `manipulator_observe` | none | `joint_positions_rad:[f64;6]` rad, `joint_velocities_rad_s:[f64;6]` rad/s, `end_position_m:[f64;3]` m, `end_orientation_xyzw:[f64;4]` unit quaternion | Strict mode verifies arm node; orientation order is x,y,z,w. |
| `manipulator_move` | `joint_positions_rad:[f64;6]` rad, `command_id:string` | `accepted:bool` | Exactly six finite targets within scene limits; target deduplicates accepted ID. |
| `stop` | `command_id:string` | `accepted:bool` | Strict mode accepts `node` equal to the selected scene catalog's base or manipulator device ID (currently `base-0` or `arm-0`) and applies a whole-robot base-and-arm stop. R05 deduplicates the request; the main-socket `accepted` bit alone does not prove dual physical hold. In managed mode, the R06 companion lane adds bounded interruption and separate base/arm proof as described below. |

Strict health proof metadata (each preceded by its binary frame header):

```json
{
  "version": "2.0.0",
  "id": "req-health-1",
  "node": "base-0",
  "op": "health"
}
```

```json
{
  "version": "2.0.0",
  "id": "req-health-1",
  "ok": true,
  "accepted": true,
  "features": [
    "strict-socket-v1"
  ],
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

Example base request and success metadata:

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "node": "base-0",
  "op": "base_move",
  "command_id": "cmd-17",
  "linear_x_m_s": 0.2,
  "linear_y_m_s": 0.0,
  "angular_z_rad_s": 0.0,
  "valid_for_ms": 200.0
}
```

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "ok": true,
  "accepted": true,
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

Example strict ownership failure:

```json
{
  "version": "2.0.0",
  "id": "req-17",
  "ok": false,
  "error": {
    "code": "node_mismatch",
    "message": "node is not the declared base device"
  },
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

<a id="lifecycle-and-failures"></a>
### Lifecycle and failures

IsOS starts the verified selected service with its scene and private socket. EOS waits for successful strict health on each declared device, then makes declared adapters ready for observation. A missing scene, incompatible protocol, malformed frame, unavailable camera or disconnected socket makes that adapter unavailable; EOS does not fabricate observations. The merged R06 companion lane supplies bounded physical stop proof; EOS owns admission closure and receipt classification; IsOS terminates and reaps selected service children after owner Stop handling. The scoped cross-owner replay proved confirmed stops in both scenes and unknown outcomes for lost stop socket and child crash; broader R06 failure qualification remains open. The simulator removes its sockets on normal exit. An identical transport retransmission with the same `command_id` receives the prior result rather than repeating motion. EOS never automatically replays an uncertain released command; it reconciles from fresh state or requires an explicitly authorized new admission. A conflicting payload under the same ID fails.

<a id="r06-managed-stop-contract"></a>
### R06 managed stop contract

This additive contract applies only to `--managed-strict-socket`. Wire `version:"2.0.0"`, framing, the existing operation names, direct-launch behavior, and R05 `(node,command_id)` retention remain intact. The managed child derives an owner-only stop socket by appending the literal ASCII suffix `.stop` to the existing `--v2-socket` path; the graph and launch arguments gain no socket field. Both paths must fit `sockaddr_un.sun_path` including NUL: the main socket path is at most 102 bytes so the stop path plus suffix and terminator fit 108 bytes. An overlong path fails startup with `socket_path_too_long`; failure to bind or secure either path also fails startup and cleans up both owned socket files. Both use mode `0600` under the existing private runtime directory; EOS derives the same path; the service supervisor removes stale owned files only after the child is reaped. Direct launch never creates this companion socket.

The stop socket has an independent listener/classifier and accepts only the existing framed `health` and `stop` operations; another parsed operation fails `unsupported_operation` before engine release. `health` on that socket checks the exact base or arm scene device ID and returns `ok:true,accepted:true,features:["strict-socket-v1","strict-stop-v1"]` only when the stop lane, engine commit fence, separate base/arm proof and cancellation path are active. Main-socket actuator health adds the same `strict-stop-v1` member only after the companion listener is ready. Both health paths return the same fresh `generation_id` for this child; inability to obtain 128 random bits fails managed startup before feature advertisement. EOS checks both features on every declared actuator, probes the stop socket and compares generation IDs before advertising movement or a terminal stop fence. `strict-socket-v1` alone remains sufficient for R05 read-only readiness. The feature is a capability claim, not proof that a particular later stop succeeded.

The existing strict `stop` operation remains a whole-robot request even when `node` is `base-0` or `arm-0`; `node` still selects the R05 deduplication key. A newly admitted stop fences all earlier movement for that child generation. The main socket continues accepting `stop` for R05 compatibility, but only a stop sent through the companion stop socket has the R06 ingress guarantee when all normal ingress slots are occupied. EOS must use the companion path. Managed `base_move` and `manipulator_move` requests add two required preconditions: current `generation_id` and `stop_epoch`. The former is a fresh random 128-bit child identity from health, encoded as exactly 32 lowercase hexadecimal ASCII characters. Missing or mismatched generation returns `stale_generation` before ledger reservation or engine release. The latter is a nonempty canonical ASCII decimal string with no sign or leading zero, except the initial value `"0"`. Missing or malformed epoch returns `stop_fenced`. EOS caches the health generation and initializes the epoch from `"0"` on a fresh child; it updates the epoch only from a fully proved stop response. A companion-socket `stop` request also requires the current generation ID, so a delayed request from a previous child cannot act on its successor. The R05-compatible main-socket `stop` accepts an absent generation ID and retains its existing ledger semantics; EOS does not use that path for R06. Direct launch and read-only operations ignore the new request fields. The stop response adds the following fields. They are present for a stop that passes validation and obtains a stop-ledger reservation, including a partial/unknown result and an identical stored duplicate; they are absent for a malformed request or pre-reservation rejection.

| Field | Type / unit | Purpose and validation |
| --- | --- | --- |
| `base_stop` | string enum / — | Exactly `"stopped"` or `"unknown"`; `stopped` means the base lease is invalidated, zero drive and current-position hold targets are committed at a specific engine step, and no pre-fence move can later write base targets. A reported command acceptance alone is insufficient. |
| `arm_stop` | string enum / — | Exactly `"stopped"` or `"unknown"`; `stopped` means the six arm targets are replaced with the observed held positions at a specific engine step, and no pre-fence move can later write arm targets. This proves a terminal commanded hold, not that residual physical velocity is mathematically zero. |
| `generation_id` | 32 lowercase hex ASCII characters / child identity | Fresh random 128-bit value for each managed child, returned by both main and companion `health` and in a strict stop result. Managed movement and companion stop requests must carry exactly the current value. It is an identity check, not an authorization secret or graph revision. A missing/wrong value fails `stale_generation` before release. |
| `stop_epoch` | nonempty decimal string / child-local generation counter | Monotonic engine fence identity, starting at `"0"` before any stop and `"1"` for the first admitted stop. It is never reused within one child process; UTF-8 ASCII digits only, no sign or leading zero except `"0"`. A managed movement request must carry the current value as a precondition. The stop response returns the newly fenced value; a duplicate returns the original value. It is evidence for correlation, not a graph revision or cross-process sequence. |

Example managed movement and companion stop requests (each uses the unchanged frame header):

```json
{
  "version": "2.0.0",
  "id": "move-req-1",
  "node": "base-0",
  "op": "base_move",
  "command_id": "cmd-1",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "0",
  "linear_x_m_s": 0.2,
  "linear_y_m_s": 0.0,
  "angular_z_rad_s": 0.0,
  "valid_for_ms": 200.0
}
```

```json
{
  "version": "2.0.0",
  "id": "stop-req-1",
  "node": "base-0",
  "op": "stop",
  "command_id": "stop-cmd-1",
  "generation_id": "00112233445566778899aabbccddeeff"
}
```

Both `base_stop` and `arm_stop` must be `"stopped"` for `ok:true,accepted:true`. If either is `"unknown"`, return `ok:false,accepted:false,error.code:"stop_outcome_unknown"` while preserving each independently proved status and the fence epoch. A timeout, engine failure, disconnection, or crash can leave either status unknown; absence of a response means both are unknown to EOS regardless of the child's actual state. A successfully parsed but pre-reservation request retains the existing validation/capacity code and has no stop proof. A cancelled, previously released motion returns `ok:false,accepted:false,error.code:"command_interrupted"`; its ledger entry remains retained and an identical retransmission returns that same result. `command_interrupted` does not prove stop. This adds `stop_outcome_unknown`, `command_interrupted`, `stop_fenced` and `stale_generation` to the R05 strict error list; direct mode's errors are unchanged. A stop result includes the existing `timestamp_ns` and `sequence` sampled **after** the hold commit; duplicates retain those values and the new fields exactly, changing only transport `id`.

**R05 replay precedence:** after normal request/version/node/typed-value, generation and canonical epoch syntax validation, the server computes the movement fingerprint from operation, canonical typed values **and the request's `stop_epoch`**. Under the same synchronization that reserves the ledger key and advances the stop fence, it looks up existing `(node,command_id)` first. An identical key/fingerprint returns its stored terminal or uncertain result, including after the current epoch has advanced; an in-progress duplicate returns `command_in_progress`, and a changed payload or epoch returns `command_id_conflict`. No duplicate releases movement again. Only a **new** key is compared with the current epoch and rejected with `stop_fenced` when stale; a new key with the current epoch may reserve and proceed to the engine commit check. This preserves R05 identical-retransmission and conflict behavior across a stop without permitting a delayed new command. A wrong child generation fails earlier with `stale_generation`, even if its numeric epoch matches after restart. EOS still never automatically replays a released uncertain command.

The stop lane's monotonic deadline is **1000 ms** from completion of a bounded valid stop frame to committed base/arm proof or `stop_outcome_unknown`. Header/metadata ingest for any one connection is capped at **250 ms** from accept, including time in the server queue; the accepted connection carries its accept time and absolute deadline to the worker. The main listener has at most 32 normal work slots and 8 ingress slots; **all eight may hold partial frames without occupying the companion stop listener**. The companion listener has three dedicated stop ingress workers, an owner-only backlog, FIFO worker assignment, the same 250 ms per-connection ingest deadline, and one reserved stop execution slot. With two earlier partial stop-socket clients and no other queued peer, the third worker can classify a valid connected stop within its own **250 ms** ingress deadline, satisfying the published **500 ms** classification bound. Three earlier partial clients may occupy all ingress workers; a later queued frame can expire before classification and EOS then treats stop as unknown. Its 1000 ms execution budget begins only after a complete valid stop frame. If connect itself fails or the owner-only backlog is saturated by other clients, EOS's outer connect deadline expires and stop is unknown. Normal work never consumes companion slots. The stop executor never waits for a normal movement or camera worker before scheduling a validated stop. Excess normal work fails or closes before engine release, and movement ledger capacity cannot consume stop ledger capacity. EOS uses its own outer deadline covering connect, complete frame write/read, and child termination; the reviewed EOS design budgets three seconds for the physical companion request. A fixed executor may finish engine work after the 1000 ms reply deadline; a timed-out or partial result is retained as `stop_outcome_unknown`, and new movement remains inhibited for this child even if late engine work later succeeds. Companion health reads cached identity and features without taking the engine mutex. An active old JPEG stream is cancelled on stop reservation; a positive stop waits for its publication gate, while a stream still blocked at the deadline makes the stop unknown. No timeout may be interpreted as a successful stop.

The child records an engine `stop_epoch` and closes the movement commit gate when the stop lane reserves a valid stop. Each movement carries the request's `stop_epoch`; the engine checks it against the current epoch while holding the same short command-state lock used to write base drive or arm targets. The stop lane increments the epoch and invalidates both leases before it samples/holds both devices. A command parsed or queued before that fence but reaching the engine afterward cannot write targets; it receives `command_interrupted` if its ledger entry was already reserved, or `stop_fenced` if a **new** key is rejected before reservation. A delayed **new** frame accepted after stop also fails `stop_fenced` because it carries the old token; an identical old-key retransmission returns its prior ledger result under the R05 rule above. If a movement entered the commit section first, the stop waits for that short section, then overwrites its target and acknowledges only after the overwrite. A successful stop must never be followed by a delayed pre-fence target write. A new command admitted by EOS after a non-latching controlled stop carries the newly proved token and may proceed; EOS owns closure of admission during emergency shutdown. The socket is owner-only and cannot grant actuator authority by itself.

Camera capture must take a bounded immutable scene/data snapshot under the command-state lock, then render on its own bounded worker/context without holding that lock. A stop cancels queued captures and fences payload publication from an in-flight capture. If EGL/JPEG cannot be interrupted, stop still reaches the engine; the capture may report `device_unavailable` or close, and the supervisor forcibly reaps the child after its deadline. The child must not detach a worker that can access destroyed model/data memory. A managed child with an unavailable GUI must fail startup, remove its socket, and never advertise `strict-stop-v1`. A child crash, hung engine, or exhausted stop ledger yields unknown stop in EOS; IsOS/EOS keep a visible failure event rather than a completed-safe-stop claim.

Successful strict stop response metadata (preceded by the unchanged frame header):

```json
{
  "version": "2.0.0",
  "id": "stop-req-1",
  "ok": true,
  "accepted": true,
  "base_stop": "stopped",
  "arm_stop": "stopped",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "1",
  "timestamp_ns": 100000000,
  "sequence": 50
}
```

Partial proof example; EOS treats the overall outcome as unknown; IsOS still terminates and reaps the service after bounded escalation:

```json
{
  "version": "2.0.0",
  "id": "stop-req-2",
  "ok": false,
  "accepted": false,
  "base_stop": "stopped",
  "arm_stop": "unknown",
  "generation_id": "00112233445566778899aabbccddeeff",
  "stop_epoch": "2",
  "error": {
    "code": "stop_outcome_unknown",
    "message": "arm stop outcome unknown"
  },
  "timestamp_ns": 102000000,
  "sequence": 51
}
```

<a id="hardware-service-runtime-control"></a>
### Hardware service runtime control

The `0.2.8` adapter boundary uses the standard hardware `command`, `mode`, `observation`, and camera `frame` ports. Its private `command_result` acknowledgement belongs to EOS. A matched structured service rejection carries `accepted:false`, `status:"failed"`, and the service error. EOS classifies the outcome and writes its own receipt. Transport failure or an uncorrelated or malformed reply fails the callback. The adapter rejects missing, unknown, or invalid standard payload fields before calling the service, then maps the accepted payload to device-specific wire fields. Exact package pins through `0.2.7` retain their older `state` output and tolerant extraction of private payload fields. The service still deduplicates by device, mode, and effective values; none of these paths bypasses EOS Dispatcher admission.

The native preset exposes `cam-0`, `base-0`, `arm-0`, and `gripper-0`. Its strict socket supports JPEG capture, SI base state/twist, six-joint state/position, gripper opening/close, generation-fenced commands, and whole-robot stop proof with separate base, arm, and gripper outcomes. The gripper observation has a named `opening` channel in percent. The scene is `pick-place` or `navigation`; the package's verified scene resource supplies the path.

The RoboCasa worker's private `observe` reply carries camera dimensions in `width_px` and `height_px` metadata and exactly `width_px × height_px × 3` RGB8 bytes in the socket payload. Metadata remains bounded to 64 KiB and the payload to 12 MiB. State observations keep their JSON `values` response. The plugin verifies the exact dimensions and byte count before emitting the graph's typed frame.

The RoboCasa preset selects three agent camera views, an independent free spectator camera, mobile base, right arm, right gripper and torso. The managed raw environment uses `BodyHardware` discovery rather than the fixed upstream Gym key converter; [body discovery](robocasa.md) owns supported controller families and omissions. Python remains in an IsOS-owned child with bytecode writes disabled. Observation timestamps preserve the latest successful reset/step measurement from the `simulation` clock (`sim.data.time` in nanoseconds). A paused world keeps that measurement time; delivery time and receive freshness remain separate. Legacy private replies without a clock still decode as `monotonic`. Base pose is world-relative; Cartesian arm status uses the actual controller base/world frame and site quaternion in `xyzw` order. Gripper and torso replies include measured `channels:[{name,value,unit}]`, using `m` for prismatic and `rad` for hinge joints. They also retain JSON `values` for adapter translation. Stop clears pending motion/mode and requires controlled robot joint positions to remain within `1e-4` for two consecutive neutral steps, with at most 24 steps. Stop advances physics without capturing camera frames during settling. Its cached result is shared by selected actuators; failure or instability remains `unknown`. Benchmark reward and success never leave the hardware boundary.

The read-only private `manifest` operation returns actual robot/controller/part metadata, scales, joint axes/types, complete observation availability and bounded omission warnings. `health.manifest_digest` is SHA-256 of its canonical JSON (sorted keys, compact separators); generated adapters pin it as `robot_manifest_digest` and reject different metadata at readiness. The selected camera set participates in this digest; regenerate after changing it. OSC rotation inputs named `droll/dpitch/dyaw` are scaled axis-angle vector components, not absolute Euler targets; physical output units are explicitly metres/radians in the manifest and its generated control description. Motion receipts are retained for up to 4096 unique command identities per worker generation; new identities reject before motion at capacity and existing identical retries remain idempotent.

For normalized RoboCasa movement, the `0.2.8` plugin forwards `lease_ms` as an optional private command field. When present, it is a nonboolean integer in 1–1000 ms and must cover one actual Gym control timestep, obtained from the selected environment in simulation time. A shorter lease or unavailable timestep rejects before queuing control or stepping physics. The lease is included in the deduplication fingerprint, so changing it under the same command ID conflicts. One accepted command advances exactly one timestep, within that simulation-time lease; it does not promise a wall-clock watchdog. Legacy requests without this field retain their existing behavior.

RoboCasa actuator replies carry the command ID and report acceptance and status for every device. Validation failures return an error on the original request. If stepping fails after control is queued, the worker retains the uncertain result for that command ID and refuses new movement.

<a id="virtual-camera-control"></a>
## Virtual camera control


The unpublished 0.2.8 candidate advertises `virtual-camera-control-v1` in device-specific `health` only for native `cam-0` and RoboCasa `robocasa/camera/free`. The graph explicitly connects the IsOS camera control node through EOS camera-control ingress to the package camera `control` input. EOS resolves the exact applied camera service endpoint and owns browser session admission, exclusive control, sequence fencing and release. The dedicated camera service owner handles the declared event input; it is not passed to actuator Dispatcher or the generic native-plugin callback. This private route changes only spectator rendering; it does not admit robot commands or advance physics. Agent cameras never advertise the feature.

The request uses the existing framed socket with `version:"2.0.0"`, `id`, `node`, `op:"camera_control"`, current `generation_id`, `session_id` (1–128 UTF-8 bytes), nonnegative safe-integer `sequence`, and `operation:"acquire"|"pose"|"release"`. `pose` additionally requires `position:[x,y,z]` in world metres (each finite and within ±1000), `yaw_deg` (finite, ±360000), and `pitch_deg` (finite, ±89). Yaw zero looks along +X, positive yaw turns toward +Y, and positive pitch looks upward. No roll is applied. Every success returns `accepted:true`, current generation and `position`, `yaw_deg`, `pitch_deg`. Acquire returns the existing camera pose to avoid a jump; release retains the last pose. Stop/run teardown fences the EOS control session. A stale generation, wrong device, invalid operation or out-of-bounds pose is rejected. RoboCasa advertises control only for a selected free camera, updates its cached spectator frame immediately, and restores the shared render camera after each render, including failures. A failed pose render retains the previous acknowledged pose and cached frame.

<a id="node-interface-layer-target"></a>

## Node interface layer target

Target IsOS **0.2.2** and saved graph format **0.2.1**. The first gate is a verified local source package whose manifest, node declarations, payloads and adapter ABI are accepted by that manager. Treat product compatibility, manifest schema, node type, graph format and socket protocol as independent identities. Prove compatibility with the actual verifier before changing a version requirement. Keep published package bytes immutable.

Keep the package node layer small. Use one binding per selected service and device, with typed request and response translation at the existing C++ adapter boundary. Reuse the native service and RoboCasa worker for simulation, device operations and Stop. Keep EOS as the owner of Dispatcher admission, deadlines, receipts and run fencing. IsOS continues to supervise the selected services. The private socket stays owner-only and evaluator data stays on its separate boundary.

| Role | Proposed MuJoCo surface | Return and lifecycle |
| --- | --- | --- |
| Publisher | Camera frames and measured base, arm, gripper and torso observations | Emit typed samples with the source clock and sequence. A sample is independent of a command receipt. Stop fences samples from the ended run. |
| Subscriber | The free-camera control event through the existing EOS camera owner | Consume a typed event. Delivery may acknowledge admission. The camera owner supplies its separately correlated pose reply. |
| Service | Existing actuator command and arm mode endpoints with explicit request and receipt ports | EOS binds each input to the selected Dispatcher part and returns one typed, correlated receipt. A receipt reports the command outcome at this boundary. Physical effects are verified through observations. |
| Action | A future bounded multi-step operation, if a product caller needs it | Require an owner-hosted goal ID, optional feedback, result, status, cancellation and Stop proof. Keep actions unavailable in this package until EOS admits a concrete path with those guarantees. |

Roles are composable on one node. Keep the exact type, payload identity, port, carrier and delivery mode at each binding. The existing EOS hardware endpoint route admits Dispatcher-backed services. A declared action or a receipt output alone provides no action runtime.

**Implementation sequence**

1. Inventory the IsOS 0.2.2 manifest and SDK inputs, and record the first rejected field, capability or ABI in a clean package Check. Resolve every incompatibility before claiming support.
2. Rewrite declarations and adapter entry points around verified service and device bindings. Keep existing graph paths, admitted ports and package pins where their contracts are compatible. Version any incompatible interface explicitly. Align the graph preparation tool with the saved-instance schema and preserve the mapping between hardware IDs and snapshot resource names.
3. Check both native and RoboCasa package graphs against the exact verified archive. Exercise every contributed device and port, correlated service success and rejection, stale Run and revision, transport failure, and confirmed Stop. Check camera and measured joint observations through their existing owner routes. Preserve the independent Dispatcher check for commands.
4. If an action is requested later, qualify its owner support separately with duplicate goal IDs, feedback and result correlation, cancellation races, and Stop during execution before advertising it.
