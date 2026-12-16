#!/usr/bin/env python3
"""Exercise isolated worker admission, deduplication, failure, and Stop."""

import sys
import json
import os
import socket
import struct
import threading
import time
from contextlib import ExitStack, closing
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from robocasa_worker import DATA_IO_WORKERS, configure_managed_renderer, reset_seed, Service, camera_dimension, camera_sizes_from_environment, create_hardware, response, serve  # noqa: E402


class ResetSeedTests(unittest.TestCase):
    def test_managed_renderer_is_explicit(self):
        with patch.dict(os.environ, {"DISPLAY": ":test", "MUJOCO_GL": "egl"}, clear=True):
            configure_managed_renderer("glx-software")
            self.assertEqual(os.environ["MUJOCO_GL"], "glx")
            self.assertEqual(os.environ["LIBGL_ALWAYS_SOFTWARE"], "1")
            self.assertEqual(os.environ["__GLX_VENDOR_LIBRARY_NAME"], "mesa")
            configure_managed_renderer("egl")
            self.assertEqual(os.environ["MUJOCO_GL"], "egl")
            self.assertNotIn("LIBGL_ALWAYS_SOFTWARE", os.environ)
            self.assertNotIn("__GLX_VENDOR_LIBRARY_NAME", os.environ)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "DISPLAY"):
                configure_managed_renderer("glx-software")
            with self.assertRaisesRegex(ValueError, "unsupported"):
                configure_managed_renderer("invalid")

    def test_unsigned_seed_boundaries(self):
        for value in ("0", "42", "4294967295"):
            self.assertEqual(reset_seed(value), int(value))
        for value in ("-1", "4294967296", "1.5", "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reset_seed(value)


class CameraControlTests(unittest.TestCase):
    def test_unselected_and_faulted_cameras_do_not_reach_hardware(self):
        class CameraHardware:
            def camera_control(self, request):
                raise AssertionError("unavailable camera reached hardware")
        for sizes, faulted in (({}, False), ({"robocasa/camera/free": (64, 64)}, True)):
            service = Service(CameraHardware(), sizes)
            service.faulted = faulted
            camera = {"op": "camera_control", "node": "robocasa/camera/free",
                      "session_id": "test", "sequence": 0, "operation": "acquire",
                      "generation_id": service.generation_id}
            with self.assertRaises(ValueError):
                service.dispatch(camera)
            health = service.dispatch({"op": "health", "node": camera["node"]})
            if not sizes:
                self.assertNotIn("virtual-camera-control-v1", health["features"])

    def test_camera_control_identity_generation_and_stop(self):
        class CameraHardware:
            def camera_control(self, request):
                if request["node"] != "robocasa/camera/free":
                    raise ValueError("fixed camera")
                return {"position": [2, 3, 4], "yaw_deg": 45, "pitch_deg": -20}
        service = Service(CameraHardware())
        camera = {"op": "camera_control", "node": "robocasa/camera/free",
                  "session_id": "test", "sequence": 0, "operation": "acquire",
                  "generation_id": service.generation_id}
        self.assertEqual(service.dispatch(camera)["position"], [2, 3, 4])
        health = service.dispatch({"op": "health", "node": camera["node"]})
        self.assertIn("virtual-camera-control-v1", health["features"])
        health = service.dispatch({"op": "health", "node": "robocasa/camera/agentview-left"})
        self.assertNotIn("virtual-camera-control-v1", health["features"])
        for changed in ({"generation_id": "stale"}, {"session_id": ""},
                        {"sequence": 0.1}, {"operation": "move"},
                        {"node": "robocasa/camera/agentview-left"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                service.dispatch({**camera, **changed})
        service.stopped = True
        with self.assertRaises(ValueError):
            service.dispatch(camera)


class FakeHardware:
    command_step_ms = 50.0

    def __init__(self):
        self.steps = 0
        self.fail = False
        self.closed = False
        self.commands = []

    def observe(self):
        return {}

    def status(self, node):
        del node
        return self.observe()

    def control(self, node, payload):
        if node == "robocasa/base/mobile-base":
            self.command_base(payload["motion"])
        elif node == "robocasa/torso/torso":
            self.command_torso(payload["motion"])
        elif node == "robocasa/arm/right-arm":
            if "mode" in payload:
                self.set_control_mode(payload["mode"])
            else:
                self.command_arm(payload["position"], payload["rotation"])
        elif node == "robocasa/gripper/right-gripper":
            self.command_gripper(payload["close"])
        else:
            raise ValueError("unknown control device")

    def command_base(self, values):
        self.commands.append(("base", values))

    def command_arm(self, position, rotation):
        self.commands.append(("arm", position, rotation))

    def command_torso(self, values):
        self.commands.append(("torso", values))

    def command_gripper(self, value):
        self.commands.append(("gripper", value))

    def set_control_mode(self, value):
        self.commands.append(("mode", value))

    def step(self):
        if self.fail:
            raise RuntimeError("step failed")
        self.steps += 1

    def stop_motion(self):
        self.step()
        return True

    def close(self):
        self.closed = True


class WorkerTests(unittest.TestCase):
    def test_normalized_lease_bounds_one_simulation_step(self):
        for node, values in (("robocasa/base/mobile-base", [0.1, 0, 0]),
                             ("robocasa/torso/torso", [0.1]),
                             ("robocasa/arm/right-arm", {"position": [0.1, 0, 0], "rotation": [0, 0, 0]})):
            with self.subTest(node=node):
                hardware = FakeHardware()
                service = Service(hardware)
                command = {"op": "command", "node": node, "command_id": "leased", "values": values}
                for lease in (1, 49, True, 50.0, 0, 1001, None):
                    with self.subTest(lease=lease), self.assertRaises(ValueError):
                        service.dispatch(command | {"lease_ms": lease})
                    self.assertEqual((hardware.commands, hardware.steps), ([], 0))
                first = service.dispatch(command | {"lease_ms": 50})
                self.assertEqual(first, service.dispatch(command | {"lease_ms": 50}))
                self.assertEqual(hardware.steps, 1)
                for changed in ({"lease_ms": 100}, {}):
                    with self.assertRaises(ValueError):
                        service.dispatch(command | changed)
                self.assertEqual(hardware.steps, 1)

    def test_arm_delta_brakes_once_then_returns_to_idle_rate(self):
        class Hardware(FakeHardware):
            idle_steps = 0
            def advance_idle(self):
                self.idle_steps += 1

        hardware = Hardware()
        service = Service(hardware)
        command = {"op": "command", "node": "robocasa/arm/right-arm", "lease_ms": 50,
                   "command_id": "arm-step", "values": {"position": [0, 0, 0.25],
                                                        "rotation": [0, 0, 0]}}
        self.assertEqual(service.tick(), 1 / 45)
        first = service.dispatch(command)
        self.assertTrue(first["accepted"])
        self.assertEqual(service.tick(), 0.05)
        self.assertEqual(service.dispatch(command), first)
        self.assertEqual(service.tick(), 1 / 45)
        self.assertEqual((hardware.steps, hardware.idle_steps), (2, 2))
        self.assertEqual(len(hardware.commands), 1)
        service.dispatch({"op": "stop"})
        service.tick()
        self.assertEqual((hardware.steps, hardware.idle_steps), (3, 2))

    def test_standard_lease_rejects_unavailable_or_invalid_timestep(self):
        for timestep in (None, 0, -1, float("nan"), float("inf"), True, "50"):
            hardware = FakeHardware()
            hardware.command_step_ms = timestep
            with self.subTest(timestep=timestep), self.assertRaises(ValueError):
                Service(hardware).dispatch({"op": "command", "node": "robocasa/base/mobile-base",
                                           "command_id": "leased", "values": [0.1, 0, 0], "lease_ms": 50})
            self.assertEqual((hardware.commands, hardware.steps), ([], 0))
        class UnavailableHardware(FakeHardware):
            @property
            def command_step_ms(self):
                raise AttributeError("unavailable")
        hardware = UnavailableHardware()
        with self.assertRaises(ValueError):
            Service(hardware).dispatch({"op": "command", "node": "robocasa/base/mobile-base",
                                       "command_id": "leased", "values": [0.1, 0, 0], "lease_ms": 50})
        self.assertEqual((hardware.commands, hardware.steps), ([], 0))

    def test_camera_dimensions_are_bounded(self):
        self.assertEqual(camera_dimension("64"), 64)
        self.assertEqual(camera_dimension("2048"), 2048)
        for value in ("0", "63", "2049", "1.5", "abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                camera_dimension(value)

    def test_missing_camera_handoff_is_rejected(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaises(KeyError):
            camera_sizes_from_environment()
        for value in ('[]', '{"robocasa/camera/agentview-left":{"camera_width":63,"camera_height":192}}',
                      '{"robocasa/camera/agentview-left":{"camera_width":true,"camera_height":192}}',
                      '{"robocasa/camera/agentview-left":{"camera_width":256}}',
                      '{"robocasa/camera/agentview-left":{"camera_width":256,"camera_height":192,"frame_encoding":"png"}}'):
            with self.subTest(value=value), patch.dict("os.environ", {"ISOS_ROBOCASA_CAMERA_SIZES": value}, clear=True), self.assertRaises(ValueError):
                camera_sizes_from_environment()

    def test_per_camera_handoff_and_resize(self):
        sizes = {"robocasa/camera/agentview-left": {"camera_width": 256, "camera_height": 192,
                                                     "jpeg_quality": 25, "capture_frequency_hz": 10, "frame_encoding": "rgb8"},
                 "robocasa/camera/agentview-right": {"camera_width": 128, "camera_height": 96},
                 "robocasa/camera/eye-in-hand": {"camera_width": 64, "camera_height": 64}}
        with patch.dict("os.environ", {"ISOS_ROBOCASA_CAMERA_SIZES": json.dumps(sizes)}, clear=True):
            selected = camera_sizes_from_environment()
        self.assertEqual(selected["robocasa/camera/agentview-right"], (128, 96))
        class Image:
            shape = (192, 256, 3)
            def tobytes(self):
                return b"\x7f" * (self.shape[0] * self.shape[1] * 3)
        cv2 = ModuleType("cv2")
        cv2.INTER_AREA = 3
        calls = []
        def resize(image, size, interpolation):
            calls.append((size, interpolation))
            output = Image()
            output.shape = (size[1], size[0], 3)
            return output
        cv2.resize = resize
        hardware = FakeHardware()
        hardware.observe = lambda: {"agentview-left": Image(), "agentview-right": Image(), "eye-in-hand": Image()}
        with patch.dict(sys.modules, {"cv2": cv2}):
            service = Service(hardware, selected)
            for device, expected in selected.items():
                result = service.dispatch({"op": "observe", "node": device})
                self.assertEqual((result["width_px"], result["height_px"], len(result["_binary"])),
                                 (*expected, expected[0] * expected[1] * 3))
        self.assertEqual(calls, [((128, 96), 3), ((64, 64), 3)])
        with self.assertRaises(ValueError):
            Service(hardware, selected).dispatch({"op": "observe", "node": "robocasa/camera/unknown"})
        with self.assertRaises(ValueError):
            Service(hardware, {}).dispatch({"op": "observe", "node": "robocasa/camera/agentview-left"})

    def test_paused_hardware_preserves_simulation_measurement_time(self):
        hardware = FakeHardware()
        hardware.measurement_clock = "simulation"
        hardware.measurement_time_ns = 50_000_000
        hardware.observe = lambda: {"base_position": type("Vector", (), {"tolist": lambda self: [0, 0, 0]})(),
                                    "base_rotation": type("Vector", (), {"tolist": lambda self: [0, 0, 0, 1]})()}
        service = Service(hardware)
        with patch("robocasa_worker.time.monotonic_ns", return_value=99_000_000_000):
            result = service.dispatch({"op": "observe", "node": "robocasa/base/mobile-base"})
        self.assertEqual(result["clock"], "simulation")
        self.assertEqual(result["timestamp_ns"], 50_000_000)
        self.assertEqual(hardware.steps, 0)

    def test_camera_dimensions_and_robot_reach_raw_environment(self):
        calls = []
        env_module = ModuleType("robocasa.utils.env_utils")
        class Env:
            def reset(self):
                pass
        env_module.create_env = lambda **kwargs: calls.append(kwargs) or Env()
        body_module = ModuleType("robocasa_core.body")
        class HardwareStub:
            def __init__(self, env, sizes, *, command_period_s):
                self.env, self.sizes = env, sizes
                self.command_period_s = command_period_s
            def reset(self, seed):
                self.seed = seed
            def manifest(self):
                return {"parts": []}
        body_module.BodyHardware = HardwareStub
        with TemporaryDirectory() as assets, patch.dict(sys.modules, {
                "robocasa.utils.env_utils": env_module,
                "robocasa_core.body": body_module}):
            hardware = create_hardware("CloseFridge", 42, assets, 1280, 720, robot="TestRobot")
        self.assertEqual(hardware.seed, 42)
        self.assertEqual(hardware.command_period_s, 0.05)
        self.assertEqual(calls[0]["camera_widths"], 1280)
        self.assertEqual(calls[0]["camera_heights"], 720)
        self.assertEqual(calls[0]["robots"], "TestRobot")
        self.assertEqual(calls[0]["control_freq"], 45)
        self.assertEqual(calls[0]["camera_names"], [])

    def test_camera_observation_uses_bounded_binary_payload(self):
        class Image:
            shape = (192, 256, 3)
            def tobytes(self):
                return b"\x7f" * (192 * 256 * 3)
        hardware = FakeHardware()
        hardware.observe = lambda: {"agentview-right": Image()}
        result = Service(hardware).dispatch({"op": "observe", "node": "robocasa/camera/agentview-right"})
        binary = result.pop("_binary")
        self.assertEqual((result["width_px"], result["height_px"]), (256, 192))
        sender, receiver = socket.socketpair()
        with closing(sender), closing(receiver):
            response(sender, result, binary)
            metadata_size, payload_size = struct.unpack("<II", receiver.recv(8))
            self.assertLess(metadata_size, 65536)
            self.assertEqual(payload_size, len(binary))
            self.assertEqual(json.loads(receiver.recv(metadata_size))["width_px"], 256)

    def test_maximum_camera_observation(self):
        class Image:
            shape = (2048, 2048, 3)
            def tobytes(self):
                return b"\x7f" * (2048 * 2048 * 3)
        hardware = FakeHardware()
        hardware.observe = lambda: {"agentview-right": Image()}
        result = Service(hardware).dispatch({"op": "observe", "node": "robocasa/camera/agentview-right"})
        self.assertEqual((result["width_px"], result["height_px"]), (2048, 2048))
        self.assertEqual(len(result["_binary"]), 12 * 1024 * 1024)

    def test_stop_lane_preempts_slow_camera_reader(self):
        class Image:
            shape = (512, 512, 3)
            def tobytes(self):
                return b"\x7f" * (512 * 512 * 3)
        hardware = FakeHardware()
        hardware.observe = lambda: {"agentview-right": Image()}
        service = Service(hardware)
        stopped = threading.Event()
        with TemporaryDirectory() as root:
            path = Path(root) / "worker.sock"
            server = threading.Thread(target=serve, args=(path, service, stopped), daemon=True)
            server.start()
            for _ in range(100):
                if path.exists() and Path(str(path) + ".stop").exists():
                    break
                time.sleep(0.01)
            with socket.socket(socket.AF_UNIX) as slow:
                slow.connect(str(path))
                request = json.dumps({"op": "observe", "node": "robocasa/camera/agentview-right"}).encode()
                slow.sendall(struct.pack("<II", len(request), 0) + request)
                time.sleep(0.05)
                started = time.monotonic()
                with socket.socket(socket.AF_UNIX) as stop:
                    stop.settimeout(1)
                    stop.connect(str(path) + ".stop")
                    request = json.dumps({"op": "stop", "generation_id": service.generation_id}).encode()
                    stop.sendall(struct.pack("<II", len(request), 0) + request)
                    metadata_size, payload_size = struct.unpack("<II", stop.recv(8))
                    self.assertEqual(payload_size, 0)
                    self.assertEqual(json.loads(stop.recv(metadata_size))["outcome"], "stopped")
                self.assertLess(time.monotonic() - started, 1)
            stopped.set()
            server.join(2)
            self.assertFalse(server.is_alive())

    def test_full_partial_ingress_does_not_block_owner_or_stop(self):
        hardware = FakeHardware()
        service = Service(hardware)
        shutdown = threading.Event()
        with TemporaryDirectory() as root:
            path = Path(root) / "worker.sock"
            stop_path = str(path) + ".stop"
            server = threading.Thread(target=serve, args=(path, service, shutdown),
                                      kwargs={"realtime": True}, daemon=True)
            server.start()
            try:
                for _ in range(100):
                    if Path(stop_path).exists() and hardware.steps:
                        break
                    time.sleep(0.01)
                start_steps = hardware.steps
                with ExitStack() as sockets:
                    for _ in range(DATA_IO_WORKERS):
                        slow = sockets.enter_context(socket.socket(socket.AF_UNIX))
                        slow.connect(str(path))
                        slow.sendall(b"\x01")
                    slow_stop = sockets.enter_context(socket.socket(socket.AF_UNIX))
                    slow_stop.connect(stop_path)
                    slow_stop.sendall(b"\x01")
                    stop = sockets.enter_context(socket.socket(socket.AF_UNIX))
                    time.sleep(0.08)
                    self.assertGreater(hardware.steps, start_steps)
                    stop.settimeout(1)
                    stop.connect(stop_path)
                    request = json.dumps({"op": "stop", "generation_id": service.generation_id}).encode()
                    started = time.monotonic()
                    stop.sendall(struct.pack("<II", len(request), 0) + request)
                    with stop.makefile("rb") as stream:
                        metadata_size, payload_size = struct.unpack("<II", stream.read(8))
                        self.assertEqual(payload_size, 0)
                        self.assertEqual(json.loads(stream.read(metadata_size))["outcome"], "stopped")
                    self.assertLess(time.monotonic() - started, 1)
            finally:
                shutdown.set()
                server.join(2)
            self.assertFalse(server.is_alive())

    def test_live_clock_advances_without_commands_and_stops(self):
        hardware = FakeHardware()
        service = Service(hardware)
        shutdown = threading.Event()
        with TemporaryDirectory() as root:
            path = Path(root) / "worker.sock"
            server = threading.Thread(
                target=serve, args=(path, service, shutdown),
                kwargs={"realtime": True}, daemon=True)
            server.start()
            try:
                deadline = time.monotonic() + 2
                while hardware.steps < 2 and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertGreaterEqual(hardware.steps, 2)
                self.assertEqual(hardware.commands, [])
                stop_path = str(path) + ".stop"
                with socket.socket(socket.AF_UNIX) as connection:
                    connection.settimeout(1)
                    connection.connect(stop_path)
                    request = json.dumps({"op": "stop", "generation_id": service.generation_id}).encode()
                    connection.sendall(struct.pack("<II", len(request), 0) + request)
                    self.assertTrue(connection.recv(8))
                steps = hardware.steps
                time.sleep(0.15)
                self.assertEqual(hardware.steps, steps)
            finally:
                shutdown.set()
                server.join(2)
            self.assertFalse(server.is_alive())

    def test_duplicate_command_does_not_step_twice(self):
        hardware = FakeHardware()
        service = Service(hardware)
        command = {"op": "command", "node": "robocasa/base/mobile-base",
                   "command_id": "c-1", "values": [0.1, 0, 0]}
        first = service.dispatch(command)
        self.assertEqual(first, service.dispatch(command | {"control_mode": "unused"}))
        self.assertEqual(hardware.steps, 1)
        with self.assertRaises(ValueError):
            service.dispatch(command | {"values": [0.2, 0, 0]})
        self.assertEqual(service.dispatch({"op": "stop"})["outcome"], "stopped")
        self.assertEqual(hardware.steps, 2)
        self.assertEqual(service.dispatch({"op": "stop"})["outcome"], "stopped")
        self.assertEqual(hardware.steps, 2)
        with self.assertRaises(ValueError):
            service.dispatch(command | {"command_id": "c-2"})

    def test_extra_fields_do_not_change_command_identity(self):
        hardware = FakeHardware()
        service = Service(hardware)
        command = {"op": "command", "node": "robocasa/arm/right-arm",
                   "command_id": "arm-1", "values": {"position": [0, 0, 0],
                                                      "rotation": [0, 0, 0], "unused": 5}}
        first = service.dispatch(command)
        self.assertEqual(first, service.dispatch(command | {
            "values": {"position": [0, 0, 0], "rotation": [0, 0, 0], "other": True}}))
        self.assertEqual(hardware.steps, 1)
        with self.assertRaises(ValueError):
            service.dispatch(command | {"control_mode": "mode", "values": 0})
        self.assertEqual(hardware.steps, 1)

    def test_step_failure_fences_commands_and_unknown_stop(self):
        hardware = FakeHardware()
        hardware.fail = True
        service = Service(hardware)
        command = {"op": "command", "node": "robocasa/gripper/right-gripper",
                   "command_id": "c-1", "values": 1}
        result = service.dispatch(command)
        self.assertEqual(result["command_id"], "c-1")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "device_unavailable")
        self.assertEqual(service.dispatch(command), result)
        self.assertFalse(service.dispatch({"op": "health"})["accepted"])
        self.assertEqual(service.dispatch({"op": "stop"})["outcome"], "unknown")


if __name__ == "__main__":
    unittest.main()
