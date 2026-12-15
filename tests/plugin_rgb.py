#!/usr/bin/env python3
"""Exercise RoboCasa RGB8 socket payload admission through the native plugin."""

import base64
import ctypes
import json
import random
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading

from plugin import Api, Host, EMIT, LOG, buffer, read_exact


def run_case(api, host, emitted, width, height, binary, expected, announced_size=None, quality=80, max_output_bytes=20 * 1024 * 1024, encoding="jpeg"):
    device = "robocasa/camera/agentview-right"
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "worker.sock")
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path)
            listener.listen(2)
            def serve():
                for operation in (("health", "observe", "observe") if expected else ("health", "observe")):
                    connection, _ = listener.accept()
                    with connection:
                        size, payload_size = struct.unpack("<II", read_exact(connection, 8))
                        assert payload_size == 0
                        request = json.loads(read_exact(connection, size))
                        assert request["op"] == operation
                        reply = {"version": "2.0.0", "id": request["id"], "ok": True,
                                 "sequence": 1, "timestamp_ns": 1}
                        if operation == "health":
                            reply.update(accepted=True, features=["strict-socket-v1"])
                            payload = b""
                        else:
                            reply.update(width_px=width, height_px=height)
                            payload = binary
                        metadata = json.dumps(reply).encode()
                        wire_size = announced_size if operation == "observe" and announced_size is not None else len(payload)
                        connection.sendall(struct.pack("<II", len(metadata), wire_size) + metadata)
                        if payload and announced_size is None:
                            try:
                                connection.sendall(payload)
                            except BrokenPipeError:
                                pass
            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            config, size = buffer({"instance": {"max_output_bytes": max_output_bytes, "node": {
                "node_type": "eos.hardware.camera.device@v0.2",
                "settings": {"jpeg_quality": quality, "frame_encoding": encoding},
                "adapter": {"settings": {"socket_path": path, "device_id": device,
                                          "service_instance": "robocasa"}}}}})
            handle = ctypes.c_void_p()
            assert api.create(config, size, ctypes.byref(host), ctypes.byref(handle)) == 0
            assert api.start(handle) == 0
            request, size = buffer({"op": "observe"})
            result = api.input(handle, request, size)
            assert (result == 0) == expected
            if expected:
                assert emitted[-1]["payload"]["width_px"] == width
                assert emitted[-1]["payload"]["height_px"] == height
                frame_bytes = base64.b64decode(emitted[-1]["payload"]["data"])
                assert emitted[-1]["payload"]["encoding"] == encoding
                if encoding == "rgb8":
                    assert frame_bytes == binary
                else:
                    assert frame_bytes.startswith(b"\xff\xd8") and frame_bytes.endswith(b"\xff\xd9")
                assert emitted[-1]["payload"]["sample"]["sequence"] == 1
                # A cached simulator state still produces a distinct graph delivery.
                assert api.input(handle, request, size) == 0
                assert emitted[-1]["payload"]["sample"]["sequence"] == 2
            assert api.stop(handle) == 0
            assert api.input(handle, request, size) != 0
            api.destroy(handle)
            worker.join(3)
            assert not worker.is_alive()
            return frame_bytes if expected else None


def control_only_case(api, host):
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "worker.sock")
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path)
            listener.listen(1)

            def serve():
                connection, _ = listener.accept()
                with connection:
                    size, extra = struct.unpack("<II", read_exact(connection, 8))
                    assert extra == 0
                    request = json.loads(read_exact(connection, size))
                    assert request["op"] == "health"
                    assert request["node"] == "cam-0"
                    assert request["camera_control_only"] is True
                    reply = json.dumps({"version": "2.0.0", "id": request["id"], "ok": True,
                                        "accepted": True, "features": ["strict-socket-v1"]}).encode()
                    connection.sendall(struct.pack("<II", len(reply), 0) + reply)

            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            config, size = buffer({"instance": {"node": {
                "node_type": "eos.hardware.camera.control@v0.2",
                "adapter": {"settings": {"socket_path": path, "device_id": "cam-0",
                                          "service_instance": "native"}}}}})
            handle = ctypes.c_void_p()
            assert api.create(config, size, ctypes.byref(host), ctypes.byref(handle)) == 0
            assert api.start(handle) == 0
            worker.join(3)
            assert not worker.is_alive()
        request, size = buffer({"op": "observe"})
        assert api.input(handle, request, size) != 0
        assert api.stop(handle) == 0
        api.destroy(handle)


def main():
    library = ctypes.CDLL(str(Path(sys.argv[1]).resolve()))
    library.isos_node_v1.restype = ctypes.POINTER(Api)
    api = library.isos_node_v1().contents
    emitted = []
    warnings = []
    @EMIT
    def emit(_, data, length):
        emitted.append(json.loads(ctypes.string_at(data, length)))
        return 0
    @LOG
    def log(_, level, data, length):
        warnings.append((level, ctypes.string_at(data, length).decode()))
    host = Host(1, ctypes.sizeof(Host), None, emit, log)
    control_only_case(api, host)
    frame = b"\x7f" * (256 * 192 * 3)
    low_quality = run_case(api, host, emitted, 256, 192, frame, True, quality=25)
    high_quality = run_case(api, host, emitted, 256, 192, frame, True, quality=95)
    assert low_quality != high_quality, "node JPEG quality must alter encoded bytes"
    noise = random.Random(42).randbytes(256 * 192 * 3)
    original = run_case(api, host, emitted, 256, 192, noise, True, quality=95)
    assert warnings == []
    budget = 32 * 1024
    assert len(base64.b64encode(original)) > budget
    recovered = run_case(api, host, emitted, 256, 192, noise, True, quality=95,
                         max_output_bytes=budget)
    assert len(json.dumps(emitted[-1], separators=(",", ":")).encode()) <= budget
    assert len(recovered) < len(original)
    assert len(warnings) == 1, warnings  # Two recovered frames share one warning window.
    level, message = warnings[0]
    assert level == 3 and message.startswith("jpeg_quality_reduced:")
    assert "frame sequence 1, requested quality 95, delivered quality " in message
    assert f"payload budget {budget} bytes" in message
    run_case(api, host, emitted, 256, 192, frame, True, encoding="rgb8")
    run_case(api, host, emitted, 256, 192, frame[:-1], False, encoding="rgb8")
    run_case(api, host, emitted, 256, 192, frame, False, encoding="rgb8",
             max_output_bytes=32 * 1024)
    run_case(api, host, emitted, 256, 192, frame, False, max_output_bytes=100)
    run_case(api, host, emitted, 256, 192, frame, True)
    run_case(api, host, emitted, 2048, 2048, b"\x7f" * (2048 * 2048 * 3), True)
    run_case(api, host, emitted, 256, 192, frame[:-1], False)
    run_case(api, host, emitted, 255, 192, frame, False)
    run_case(api, host, emitted, 2049, 192, frame, False)
    run_case(api, host, emitted, 256, 192, b"", False, 12 * 1024 * 1024 + 1)
    assert len(warnings) == 1, warnings
    print("RoboCasa RGB8 exact, truncated, mismatched, out-of-bounds and oversized payload: PASS")


if __name__ == "__main__":
    main()
