#!/usr/bin/env python3
"""Exercise v2 capture isolation, delivery and Stop against a framed Unix peer."""

import ctypes
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time

from plugin import read_exact
from plugin_v2 import Api, EMIT, Host, LOG, argument


def receive(listener, op, device):
    connection, _ = listener.accept()
    connection.settimeout(2)
    size, binary = struct.unpack("<II", read_exact(connection, 8))
    request = json.loads(read_exact(connection, size))
    assert not binary and request["op"] == op and request["node"] == device
    return connection, request["id"]


def reply(connection, request_id, payload=b""):
    data = json.dumps(dict(ok=True, accepted=True, version="2.0.0", id=request_id,
                           features=["strict-socket-v1"], width_px=64, height_px=64,
                           clock="simulation", sequence=45, timestamp_ns=9876)).encode()
    connection.sendall(struct.pack("<II", len(data), len(payload)) + data + payload)


def exercise(api, listener, path):
    callbacks, frames, proofs = [], [], []
    reject = True

    @EMIT
    def emit(_, data, size):
        callbacks.append(threading.get_ident())
        frames.append(json.loads(ctypes.string_at(data, size)))
        return -7 if reject else 0

    @LOG
    def log(_, level, data, size):
        callbacks.append(threading.get_ident())

    @EMIT
    def proof(_, data, size):
        callbacks.append(threading.get_ident())
        proofs.append(json.loads(ctypes.string_at(data, size)))
        return 0

    host = Host(2, ctypes.sizeof(Host), None, emit, log, proof)
    handles = []
    observe = argument({"op": "observe"})
    stop = argument({"run_id": "run", "revision": "rev"})

    def start(device, encoding="jpeg", control=False):
        kind = "control" if control else "device"
        config = argument({"run_id": "run", "revision": "rev", "instance": {"node": {
            "node_type": f"eos.hardware.camera.{kind}@v0.2",
            "settings": {"frame_encoding": encoding},
            "adapter": {"settings": {"socket_path": path, "device_id": device,
                                     "service_instance": "robocasa"}}}}})
        handle = ctypes.c_void_p()
        assert api.create(*config, ctypes.byref(host), ctypes.byref(handle)) == 0
        handles.append(handle)
        with ThreadPoolExecutor(1) as pool:
            started = pool.submit(api.start, handle)
            conn, key = receive(listener, "health", device)
            with conn:
                reply(conn, key)
            assert started.result(timeout=2) == 0
        return handle

    def poll_until(handle, expected, count):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            status = api.observe(handle, *observe)
            if status or (expected == 0 and len(frames) == count):
                assert status == expected and len(frames) == count
                return
            time.sleep(0.002)
        raise AssertionError("capture did not complete")

    try:
        left = start("left")
        right = start("right", "rgb8")
        control = start("control", control=True)
        assert api.observe(control, *observe) < 0
        assert api.observe(left, *observe) == 0
        blocked, _ = receive(listener, "observe", "left")
        with blocked:
            for _ in range(8):
                assert api.observe(left, *observe) == 0
            assert api.observe(right, *observe) == 0
            conn, key = receive(listener, "observe", "right")
            assert not frames
            with conn:
                reply(conn, key, bytes(64 * 64 * 3))
            poll_until(right, -7, 1)
            assert frames[0]["payload"]["sample"]["sequence"] == 1
            reject = False
            assert api.observe(right, *observe) == 0
            conn, key = receive(listener, "observe", "right")
            with conn:
                reply(conn, key, b"short")
            poll_until(right, -1, 1)
            assert api.observe(right, *observe) == 0
            conn, key = receive(listener, "observe", "right")
            with conn:
                reply(conn, key, bytes(64 * 64 * 3))
            poll_until(right, 0, 2)
            sample = frames[-1]["payload"]["sample"]
            assert sample["sequence"] == 1 and sample["source_time_ns"] == 9876
            assert frames[-1]["payload"]["encoding"] == "rgb8"
            # A valid Stop interrupts the outstanding read. A stale fence cannot.
            pending, _ = receive(listener, "observe", "right")
            with pending:
                assert api.stop(right, *argument({"run_id": "stale"})) < 0
                assert not proofs and api.observe(right, *observe) == 0
                before = time.monotonic()
                assert api.stop(right, *stop) == 0
                assert time.monotonic() - before < 0.8
                assert pending.recv(1) == b""
            assert proofs[-1]["outcome"] == "stopped"
            assert api.observe(right, *observe) < 0
            # The other peer never replied. Report its deadline, then retry.
            poll_until(left, -1, 2)
            assert blocked.recv(1) == b""
        assert api.observe(left, *observe) == 0
        conn, key = receive(listener, "observe", "left")
        with conn:
            reply(conn, key, bytes(64 * 64 * 3))
        poll_until(left, 0, 3)
        assert frames[-1]["payload"]["encoding"] == "jpeg"
        pending, _ = receive(listener, "observe", "left")
        with pending:
            api.destroy(handles.pop(0))
            assert pending.recv(1) == b""
        assert set(callbacks) == {threading.get_ident()}
        assert len(frames) == 3
    finally:
        for handle in handles:
            api.destroy(handle)


if __name__ == "__main__":
    library = ctypes.CDLL(str(Path(sys.argv[1]).resolve()))
    library.isos_node_v2.restype = ctypes.POINTER(Api)
    with tempfile.TemporaryDirectory() as directory, socket.socket(socket.AF_UNIX) as listener:
        path = str(Path(directory) / "capture.sock")
        listener.bind(path)
        listener.listen(8)
        listener.settimeout(2)
        exercise(library.isos_node_v2().contents, listener, path)
