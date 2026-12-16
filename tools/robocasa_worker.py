#!/usr/bin/env python3
"""IsOS-owned, isolated RoboCasa hardware service.

The private socket accepts one bounded JSON request per connection. This worker
owns the Gym environment and serializes every step, so Python is never loaded
into EOS and the GIL does not cross the native node ABI.
"""

from __future__ import annotations

import argparse
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
import json
import logging
import math
import os
from pathlib import Path
from queue import Empty, Full, Queue
import select
import socket
import struct
import threading
import time
from typing import Any


ROBOCASA_IDLE_HZ = 45
ROBOCASA_COMMAND_PERIOD_S = 0.050
MAX_REQUEST = 65536
DATA_IO_WORKERS = 8
STOP_IO_WORKERS = 2
INGRESS_TIMEOUT = 0.25
OWNER_TIMEOUT = 2
RESPONSE_TIMEOUT = 2
CAMERA_NODES = frozenset((
    "robocasa/camera/agentview-left", "robocasa/camera/agentview-right",
    "robocasa/camera/eye-in-hand", "robocasa/camera/free"))


def read_exact(stream: socket.socket, count: int, deadline: float | None = None) -> bytes:
    result = bytearray()
    while len(result) < count:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("request ingest deadline elapsed")
            stream.settimeout(remaining)
        block = stream.recv(count - len(result))
        if not block:
            raise ConnectionError("short frame")
        result.extend(block)
    return bytes(result)


def response(stream: socket.socket, payload: dict[str, Any], binary: bytes = b"") -> None:
    body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()
    if len(body) > MAX_REQUEST or len(binary) > 12 * 1024 * 1024:
        raise ValueError("reply exceeds bound")
    deadline = time.monotonic() + RESPONSE_TIMEOUT
    stream.settimeout(RESPONSE_TIMEOUT)
    stream.sendall(struct.pack("<II", len(body), len(binary)) + body)
    if binary:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("reply deadline elapsed")
        stream.settimeout(remaining)
        stream.sendall(binary)


def camera_dimension(value: str) -> int:
    try:
        dimension = int(value)
    except ValueError as error:
        raise ValueError("camera dimension must be an integer from 64 to 2048") from error
    if not 64 <= dimension <= 2048:
        raise ValueError("camera dimension must be an integer from 64 to 2048")
    return dimension


def camera_sizes_from_environment() -> dict[str, tuple[int, int]]:
    raw = os.environ["ISOS_ROBOCASA_CAMERA_SIZES"]
    if len(raw) > 4096:
        raise ValueError("camera settings exceed bound")
    values = json.loads(raw)
    if not isinstance(values, dict):
        raise ValueError("camera settings must be an object")
    if len(values) > 32:
        raise ValueError("too many camera settings")
    sizes: dict[str, tuple[int, int]] = {}
    for device, settings in values.items():
        if not device.startswith("robocasa/camera/"):
            continue
        if (not isinstance(settings, dict) or not {"camera_width", "camera_height"} <= set(settings)
                or set(settings) - {"camera_width", "camera_height", "jpeg_quality", "capture_frequency_hz", "frame_encoding"}):
            raise ValueError("camera node requires width and height")
        if settings.get("frame_encoding", "jpeg") not in ("jpeg", "rgb8"):
            raise ValueError("unsupported camera frame encoding")
        width, height = settings["camera_width"], settings["camera_height"]
        if type(width) is not int or type(height) is not int:
            raise ValueError("camera dimensions must be integers")
        sizes[device] = (camera_dimension(str(width)), camera_dimension(str(height)))
    return sizes


def reset_seed(value: str) -> int:
    """Gym's package seed is an unsigned 32-bit integer."""
    seed = int(value)
    if not 0 <= seed <= 4294967295:
        raise ValueError("reset seed must be from 0 to 4294967295")
    return seed


def configure_managed_renderer(backend: str) -> None:
    """Configure the package-selected renderer before importing MuJoCo."""
    if backend == "egl":
        os.environ.pop("LIBGL_ALWAYS_SOFTWARE", None)
        os.environ.pop("__GLX_VENDOR_LIBRARY_NAME", None)
        os.environ["MUJOCO_GL"] = "egl"
    elif backend == "glx-software":
        if not os.environ.get("DISPLAY"):
            raise ValueError("RoboCasa software GLX requires an accessible X11 DISPLAY")
        os.environ.update(MUJOCO_GL="glx", LIBGL_ALWAYS_SOFTWARE="1",
                          __GLX_VENDOR_LIBRARY_NAME="mesa")
    else:
        raise ValueError("unsupported RoboCasa rendering backend")


def create_hardware(task: str, seed: int, assets: str, width: int, height: int,
                    robot: str | None = None, camera_sizes=None):
    if not assets or not Path(assets).is_dir():
        raise ValueError("configured RoboCasa assets are unavailable")
    os.environ["ROBOSUITE_ASSETS_ROOT"] = assets
    os.environ.setdefault("MUJOCO_GL", "egl")
    from robocasa.utils.env_utils import create_env
    from robocasa_core.body import BodyHardware

    selected_robot = robot or os.environ.get("ISOS_ROBOCASA_ROBOT", "PandaOmron")
    env = create_env(env_name=task, robots=selected_robot, seed=seed, split="target",
                     control_freq=ROBOCASA_IDLE_HZ, generative_textures=False,
                     camera_names=[], renderer="mujoco", render_camera=None,
                     camera_widths=width, camera_heights=height)
    sizes = camera_sizes if camera_sizes is not None else {
        device: (width, height) for device in CAMERA_NODES}
    env.reset()  # RoboCasa constructs controllers during its first reset.
    hardware = BodyHardware(env, sizes, command_period_s=ROBOCASA_COMMAND_PERIOD_S)
    hardware.reset(seed)
    print(json.dumps({"event": "robot_manifest", **hardware.manifest()}), flush=True)
    return hardware


class Service:
    def __init__(self, hardware, camera_sizes: dict[str, tuple[int, int]] | None = None):
        self.hardware = hardware
        self.camera_sizes = camera_sizes
        self.lock = threading.Lock()
        self.stopped = False
        self.stop_result: dict[str, Any] | None = None
        self.faulted = False
        self.commands: dict[str, dict[str, Any]] = {}
        self.sequence = 0
        self._settle_arm = False
        self._record_measurement()
        self.manifest_digest = hardware.manifest_digest() if hasattr(hardware, "manifest_digest") else ""
        self.generation_id = os.environ.get("ISOS_PACKAGE_GENERATION", "")

    def _record_measurement(self) -> None:
        self.measurement_clock = getattr(self.hardware, "measurement_clock", "monotonic")
        self.measurement_time_ns = getattr(self.hardware, "measurement_time_ns", time.monotonic_ns())
        if self.measurement_clock not in ("simulation", "monotonic", "system") or type(self.measurement_time_ns) is not int or self.measurement_time_ns < 0:
            raise ValueError("invalid hardware measurement clock")

    def _advance(self, *, idle: bool = False) -> None:
        """Advance one control step under the service's hardware lock."""
        try:
            advance = getattr(self.hardware, "advance", self.hardware.step)
            if idle:
                advance = getattr(self.hardware, "advance_idle", advance)
            advance()
            self.sequence += 1
            self._record_measurement()
        except Exception:
            self.faulted = True
            raise

    def tick(self) -> float:
        """Advance with the hardware's neutral or latched inputs."""
        with self.lock:
            idle_period = 1 / ROBOCASA_IDLE_HZ
            if self.stopped or self.faulted:
                return idle_period
            # The first neutral arm step brakes the preceding delta. Shortening
            # that step changes the settled displacement even at equal input.
            settle, self._settle_arm = self._settle_arm, False
            try:
                self._advance(idle=not settle)
            except Exception:
                logging.exception("RoboCasa autonomous control step failed")
            return self.hardware.command_step_ms / 1000 if settle else idle_period

    def _supports_camera_control(self, node: object) -> bool:
        if node != "robocasa/camera/free" or not hasattr(self.hardware, "camera_control"):
            return False
        supports = getattr(self.hardware, "supports_camera_control", None)
        if supports is not None:
            return supports(node)
        return self.camera_sizes is None or node in self.camera_sizes

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        op = request.get("op")
        with self.lock:
            if op in ("command", "stop") and request.get("generation_id", "") != self.generation_id:
                raise ValueError("stale service generation")
            if op == "health":
                return {"version": "2.0.0", "accepted": not self.stopped and not self.faulted,
                        "features": ["strict-socket-v1", "strict-stop-v1"] + (["virtual-camera-control-v1"]
                                     if self._supports_camera_control(request.get("node")) else []),
                        "timestamp_ns": time.monotonic_ns(),
                        "generation_id": self.generation_id, "sequence": self.sequence,
                        "manifest_digest": self.manifest_digest}
            if op == "camera_control":
                if self.stopped or self.faulted or request.get("generation_id", "") != self.generation_id:
                    raise ValueError("service is not ready or generation is stale")
                if not self._supports_camera_control(request.get("node")):
                    raise ValueError("camera is not selected or controllable")
                session, sequence = request.get("session_id"), request.get("sequence")
                if (not isinstance(session, str) or not 1 <= len(session.encode()) <= 128
                        or type(sequence) not in (int, float) or not 0 <= sequence <= 9007199254740991
                        or int(sequence) != sequence
                        or request.get("operation") not in ("acquire", "pose", "release")):
                    raise ValueError("invalid camera control request")
                return {"version": "2.0.0", "accepted": True, "generation_id": self.generation_id,
                        **self.hardware.camera_control(request)}
            if op == "manifest":
                return {"generation_id": self.generation_id, **self.hardware.manifest()}
            if op == "observe":
                if self.stopped or self.faulted:
                    raise ValueError("service is not ready")
                node = request.get("node")
                observation = self.hardware.status(node)
                keys = tuple(observation) if hasattr(self.hardware, "manifest") else {
                    "robocasa/base/mobile-base": ("base_position", "base_rotation"),
                    "robocasa/arm/right-arm": ("end_effector_position_relative", "end_effector_rotation_relative"),
                    "robocasa/gripper/right-gripper": ("gripper_qpos",),
                    "robocasa/camera/agentview-left": ("agentview-left",),
                    "robocasa/camera/agentview-right": ("agentview-right",),
                    "robocasa/camera/eye-in-hand": ("eye-in-hand",),
                }.get(node)
                if keys is None:
                    raise ValueError("unknown observation device")
                if node.startswith("robocasa/camera/"):
                    if self.camera_sizes is not None and node not in self.camera_sizes:
                        raise ValueError("camera node is not selected")
                    image = observation[keys[0]]
                    height, width, channels = image.shape
                    if channels != 3 or not 64 <= width <= 2048 or not 64 <= height <= 2048:
                        raise ValueError("invalid camera shape")
                    requested = self.camera_sizes.get(node) if self.camera_sizes is not None else None
                    if requested and requested != (width, height):
                        import cv2
                        image = cv2.resize(image, requested, interpolation=cv2.INTER_AREA)
                        height, width, channels = image.shape
                    return {"generation_id": self.generation_id, "sequence": self.sequence,
                            "timestamp_ns": self.measurement_time_ns, "clock": self.measurement_clock, "node": node,
                            "width_px": width, "height_px": height,
                            "_binary": image.tobytes()}
                values = {key: observation[key].tolist() for key in keys}
                channels = self.hardware.channels(node) if hasattr(self.hardware, "channels") and node.split("/")[1] in ("torso", "gripper") else None
                return {"generation_id": self.generation_id, "sequence": self.sequence,
                        "timestamp_ns": self.measurement_time_ns, "clock": self.measurement_clock, "node": node, "values": values,
                        **({"channels": channels} if channels is not None else {})}
            if op == "command":
                if self.stopped:
                    raise ValueError("service is not ready")
                command_id = request.get("command_id")
                if not isinstance(command_id, str) or not 1 <= len(command_id) <= 128:
                    raise ValueError("invalid command ID")
                node = request.get("node")
                values = request.get("values")
                group = node.split("/")[1] if isinstance(node, str) and len(node.split("/")) == 3 else ""
                twist = group == "base" and request.get("control_mode") == "twist"
                mode = "twist" if twist else "mode" if group == "arm" and request.get("control_mode") == "mode" else "command"
                if group == "arm" and mode == "mode":
                    payload = {"mode": values}
                elif group == "arm" and isinstance(values, dict):
                    payload = {key: values[key] for key in ("position", "rotation") if key in values}
                elif group in ("base", "torso"):
                    payload = {"motion": values}
                elif group == "gripper":
                    payload = {"close": values}
                else:
                    raise ValueError("unknown command device")
                fingerprint = {"node": node, "control_mode": mode, "payload": payload}
                if twist:
                    if not hasattr(self.hardware, "base_twist"):
                        raise ValueError("base twist requires a qualified controller")
                    if "lease_ms" in request and type(request["lease_ms"]) is not int:
                        raise ValueError("invalid base twist lease")
                    fingerprint["hold"] = {
                        key: request[key] for key in ("lease_ms", "max_hold_ms") if key in request
                    }
                elif "lease_ms" in request:
                    lease = request["lease_ms"]
                    if type(lease) is not int or not 1 <= lease <= 1000:
                        raise ValueError("invalid normalized command lease")
                    if group not in ("base", "torso", "arm") or mode != "command":
                        raise ValueError("lease requires normalized movement")
                    try:
                        step_ms = self.hardware.command_step_ms
                    except AttributeError as error:
                        raise ValueError("command timestep is unavailable") from error
                    if isinstance(step_ms, bool) or not isinstance(step_ms, (int, float)) or not math.isfinite(step_ms) or step_ms <= 0 or step_ms > lease:
                        raise ValueError("lease is shorter than the simulation command step")
                    fingerprint["lease_ms"] = lease
                prior = self.commands.get(command_id)
                if prior is not None:
                    if prior["fingerprint"] != fingerprint:
                        raise ValueError("command ID conflict")
                    return prior["result"]
                if self.faulted:
                    raise ValueError("service is not ready")
                if len(self.commands) >= 4096:
                    raise ValueError("command receipt capacity reached; restart run")
                if twist:
                    self.hardware.base_twist(node, values, request.get("lease_ms"),
                                             max_hold_ms=request.get("max_hold_ms", 1000))
                else:
                    self.hardware.control(node, payload)
                try:
                    self._advance()
                except Exception:
                    logging.exception("RoboCasa command control step failed")
                    result = {
                        "ok": False, "accepted": False, "status": "failed",
                        "error": {"code": "device_unavailable",
                                  "message": "simulation step outcome uncertain"},
                    }
                else:
                    self._settle_arm = group == "arm" and mode == "command"
                    result = {"accepted": True, "status": "succeeded",
                              "timestamp_ns": self.measurement_time_ns}
                result.update(version="2.0.0", sequence=self.sequence, generation_id=self.generation_id,
                              command_id=command_id)
                self.commands[command_id] = {"fingerprint": fingerprint, "result": result}
                return result
            if op == "stop":
                if self.stop_result is not None:
                    return self.stop_result
                self.stopped = True
                outcome = "unknown"
                if not self.faulted:
                    try:
                        if self.hardware.stop_motion():
                            self.sequence += 1
                            outcome = "stopped"
                    except Exception:
                        self.faulted = True
                self.stop_result = {"outcome": outcome, "generation_id": self.generation_id,
                        "sequence": self.sequence, "base_stop": outcome,
                        "arm_stop": outcome, "torso_stop": outcome,
                        "gripper_stop": outcome}
                return self.stop_result
            raise ValueError("unsupported operation")


@dataclass
class OwnerRequest:
    request: dict[str, Any]
    expires_at: float
    reply: Future[dict[str, Any]]


def request_error(request: dict[str, Any] | None, error: Exception) -> dict[str, Any]:
    reply: dict[str, Any] = {"ok": False, "error": type(error).__name__}
    if request is not None and request.get("op") == "command":
        reply.update(version="2.0.0", id=request.get("id"), command_id=request.get("command_id"),
                     accepted=False, status="failed",
                     error={"code": "invalid_movement", "message": str(error)[:512]})
    return reply


def exchange(
    connection: socket.socket,
    stop_lane: bool,
    accepted_at: float,
    requests: Queue[OwnerRequest],
    notifier: socket.socket,
    closing: threading.Event,
    slots: threading.BoundedSemaphore,
) -> None:
    try:
        with connection:
            request = None
            binary = b""
            try:
                deadline = accepted_at + INGRESS_TIMEOUT
                size, payload_size = struct.unpack("<II", read_exact(connection, 8, deadline))
                if not 0 < size <= MAX_REQUEST or payload_size:
                    raise ValueError("invalid frame size")
                parsed = json.loads(read_exact(connection, size, deadline))
                if not isinstance(parsed, dict):
                    raise ValueError("request must be an object")
                request = parsed
                if stop_lane and request.get("op") not in ("stop", "health"):
                    raise ValueError("stop lane accepts only stop or health")
                pending = OwnerRequest(request, time.monotonic() + OWNER_TIMEOUT, Future())
                requests.put_nowait(pending)
                if closing.is_set():
                    pending.reply.cancel()
                else:
                    try:
                        notifier.send(b"\0")
                    except BlockingIOError:
                        pass  # An unread byte already makes the owner runnable.
                try:
                    reply = pending.reply.result(timeout=OWNER_TIMEOUT)
                except TimeoutError:
                    if not pending.reply.cancel():
                        # A timed-out callback may already have reached the simulator.
                        # Close the connection so EOS treats the outcome as unknown.
                        return
                    raise
                binary = reply.pop("_binary", b"")
            except (ValueError, OSError, CancelledError, Full) as error:
                reply = request_error(request, error)
            try:
                response(connection, reply, binary)
            except (OSError, ValueError):
                pass
    finally:
        slots.release()


def serve(socket_path: Path, service: Service, stop_event: threading.Event | None = None,
          *, realtime: bool = False) -> None:
    period = service.hardware.command_step_ms / 1000 if realtime else None
    if period is not None and (not math.isfinite(period) or period <= 0):
        raise ValueError("invalid simulation control period")
    next_tick = time.monotonic() + 1 / ROBOCASA_IDLE_HZ if realtime else None
    socket_path.parent.mkdir(parents=True, exist_ok=True)
    if socket_path.exists():
        raise ValueError("socket path already exists")
    stop_path = Path(str(socket_path) + ".stop")
    if stop_path.exists():
        raise ValueError("stop socket path already exists")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener, \
            socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stop_listener:
        listener.bind(str(socket_path))
        socket_path.chmod(0o600)
        listener.listen(8)
        stop_listener.bind(str(stop_path))
        stop_path.chmod(0o600)
        stop_listener.listen(8)
        print("robocasa_worker_ready", flush=True)

        wake, notifier = socket.socketpair()
        data_requests: Queue[OwnerRequest] = Queue(DATA_IO_WORKERS)
        stop_requests: Queue[OwnerRequest] = Queue(STOP_IO_WORKERS)
        closing = threading.Event()
        with wake, notifier, \
                ThreadPoolExecutor(DATA_IO_WORKERS, thread_name_prefix="robocasa-data") as data_io, \
                ThreadPoolExecutor(STOP_IO_WORKERS, thread_name_prefix="robocasa-stop") as stop_io:
            wake.setblocking(False)
            notifier.setblocking(False)
            data_slots = threading.BoundedSemaphore(DATA_IO_WORKERS)
            stop_slots = threading.BoundedSemaphore(STOP_IO_WORKERS)
            listeners = {
                listener: (data_io, data_slots, data_requests),
                stop_listener: (stop_io, stop_slots, stop_requests),
            }
            try:
                while stop_event is None or not stop_event.is_set():
                    timeout = 0.5 if next_tick is None else min(0.5, max(0, next_tick - time.monotonic()))
                    if not stop_requests.empty() or not data_requests.empty():
                        timeout = 0
                    ready, _, _ = select.select([wake, stop_listener, listener], [], [], timeout)
                    if stop_event is not None and stop_event.is_set():
                        break
                    if wake in ready:
                        wake.recv(1024)
                    for chosen in (stop_listener, listener):
                        if chosen not in ready:
                            continue
                        connection, _ = chosen.accept()
                        executor, slots, requests = listeners[chosen]
                        if not slots.acquire(blocking=False):
                            connection.close()
                            continue
                        executor.submit(exchange, connection, chosen is stop_listener,
                                        time.monotonic(), requests, notifier, closing, slots)

                    # Never yield an admitted Stop to a queued data request.
                    # The simulator and its GL context stay on this thread.
                    for requests in (stop_requests, data_requests):
                        try:
                            pending = requests.get_nowait()
                        except Empty:
                            continue
                        if time.monotonic() >= pending.expires_at:
                            pending.reply.cancel()
                            continue
                        if not pending.reply.set_running_or_notify_cancel():
                            continue
                        previous_sequence = service.sequence
                        step_started = time.monotonic()
                        try:
                            result = service.dispatch(pending.request)
                            reply = {"ok": True, "id": pending.request.get("id"), **result}
                        except (ValueError, ConnectionError, TimeoutError, KeyError) as error:
                            reply = request_error(pending.request, error)
                        pending.reply.set_result(reply)
                        if period is not None and service.sequence != previous_sequence:
                            next_tick = max(step_started + period, time.monotonic())
                        break

                    if service.stopped or service.faulted:
                        next_tick = None
                    elif (period is not None and next_tick is not None
                          and time.monotonic() >= next_tick and stop_requests.empty()):
                        step_started = time.monotonic()
                        interval = service.tick()
                        next_tick = max(step_started + interval, time.monotonic())
            finally:
                closing.set()
                for requests in (stop_requests, data_requests):
                    while not requests.empty():
                        requests.get_nowait().reply.cancel()
                socket_path.unlink(missing_ok=True)
                stop_path.unlink(missing_ok=True)
                service.hardware.close()
                print("robocasa_worker_stopped", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", type=Path, required=True)
    args = parser.parse_args()
    backend = os.environ.get("ISOS_ROBOCASA_RENDER_BACKEND")
    if backend is not None:
        configure_managed_renderer(backend)
    task = os.environ.get("ISOS_ROBOCASA_TASK", "CloseFridge")
    seed = reset_seed(os.environ.get("ISOS_ROBOCASA_SEED", "42"))
    assets = os.environ.get("ISOS_ROBOCASA_ASSETS", "")
    sizes = camera_sizes_from_environment()
    width = max((size[0] for size in sizes.values()), default=64)
    height = max((size[1] for size in sizes.values()), default=64)
    serve(args.socket, Service(create_hardware(task, seed, assets, width, height, camera_sizes=sizes), sizes), realtime=True)


if __name__ == "__main__":
    main()
