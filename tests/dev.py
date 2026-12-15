#!/usr/bin/env python3
"""Exercise native dev HTTP and WebSocket command outcomes."""

import base64
import http.client
import json
import math
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time


JOINTS = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
          "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]


def http_command(port, command):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", "/v1/command", json.dumps(command),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        assert response.status == 200
        return json.load(response)
    finally:
        connection.close()


def observation(port, device):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", f"/v1/observation/{device}")
        response = connection.getresponse()
        assert response.status == 200
        return json.load(response)
    finally:
        connection.close()


def observation_rejection(port, device):
    """Fetch an observation expected to be rejected; return (status, body)."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", f"/v1/observation/{device}")
        response = connection.getresponse()
        return response.status, json.load(response)
    finally:
        connection.close()


def websocket_command(port, command):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        key = base64.b64encode(os.urandom(16)).decode()
        connection.sendall((f"GET /v1/ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                            f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\n\r\n").encode())
        with connection.makefile("rb") as reader:
            assert reader.readline().startswith(b"HTTP/1.1 101 ")
            for header in reader:
                if header == b"\r\n":
                    break
            else:
                raise AssertionError("incomplete WebSocket handshake")
            body = json.dumps(command).encode()
            mask = os.urandom(4)
            length = bytes([128 + len(body)]) if len(body) < 126 else b"\xfe" + struct.pack("!H", len(body))
            connection.sendall(b"\x81" + length + mask +
                               bytes(byte ^ mask[index % 4] for index, byte in enumerate(body)))
            opcode, size = reader.read(2)
            assert opcode == 0x81 and size < 128
            if size == 126:
                size, = struct.unpack("!H", reader.read(2))
            return json.loads(reader.read(size))


def main():
    executable, scene = sys.argv[1:]
    with tempfile.TemporaryDirectory() as directory:
        endpoint = Path(directory) / "dev.port"
        process = subprocess.Popen([executable, "--scene", scene, "--launch-mode", "dev",
                                    "--manual-step", "--endpoint-file", str(endpoint)])
        try:
            for _ in range(100):
                assert process.poll() is None
                if endpoint.exists() and endpoint.read_text().strip():
                    break
                time.sleep(0.05)
            port = int(endpoint.read_text())
            assert not list(endpoint.parent.glob("*.sock"))
            joints = {"type": "joint_position_command@v0.2",
                      "payload": {"joint_names": JOINTS, "position_rad": [-1.2, -1.4, 1.3, -1.5, -1.4, 0]}}
            result = http_command(port, joints)
            assert result["ok"] and result["status"] == "succeeded", result
            assert result["sequence"] > 0 and result["accepted"] is True, result

            arm = observation(port, "arm-0")
            assert arm["type"] == "joint_state@v0.2" and arm["payload"]["joint_names"] == JOINTS
            assert abs(arm["payload"]["position_rad"][1] + 1.4) < 0.035
            base = observation(port, "base-0")
            assert base["type"] == "base_state@v0.2" and base["payload"]["sample"]["clock"] == "simulation"
            assert observation(port, "gripper-0")["type"] == "gripper_state@v0.2"

            # dev-only object-pose observation: every free body, world frame.
            # assets/scene.xml has benchmark_object; dev/scene.xml adds three props.
            objects = observation(port, "obj-0")
            assert objects["type"] == "object_pose_state@v0.1", objects
            names = {o["name"] for o in objects["payload"]["objects"]}
            assert "benchmark_object" in names, names
            for o in objects["payload"]["objects"]:
                assert len(o["position_m"]) == 3, o
            status, unknown = observation_rejection(port, "nope")
            assert status == 404 and unknown["error"]["code"] == "device_unavailable", (status, unknown)

            pose = observation(port, "arm-pose")
            assert pose["type"] == "pose_state@v0.2"
            full_target = pose["payload"]
            displaced = observation(port, "arm-0")["payload"]["position_rad"]
            displaced[0] += 0.15
            assert http_command(port, {"type": joints["type"], "payload": {
                "joint_names": JOINTS, "position_rad": displaced}})["status"] == "succeeded"
            pose_type = "end_effector_pose_command@v0.1"
            pose_goal = {"type": pose_type, "payload": {
                "reference": "absolute", "frame_id": "robot_base",
                "position_m": full_target["position_m"],
                "orientation_quat_xyzw": full_target["orientation_xyzw"]}}
            pose_result = websocket_command(port, pose_goal)
            actual_pose = observation(port, "arm-pose")["payload"]
            assert pose_result["status"] == "succeeded", (pose_result, full_target, actual_pose)
            assert math.dist(actual_pose["position_m"], full_target["position_m"]) < 0.02, (actual_pose, full_target)
            alignment = abs(sum(a * b for a, b in zip(actual_pose["orientation_xyzw"],
                                                      full_target["orientation_xyzw"])))
            assert 2 * math.acos(min(alignment, 1.0)) < 0.08
            pose_goal["payload"]["orientation_quat_xyzw"] = [0, 0, 0, 0]
            assert http_command(port, pose_goal)["error"]["code"] == "invalid_pose"

            relative = {"type": pose_type, "payload": {
                "reference": "relative", "position_m": [0, 0, 0],
                "orientation_quat_xyzw": [0, 0, 0, 1]}}
            assert http_command(port, relative)["status"] == "succeeded"

            bad_goal = {"type": pose_type, "payload": {
                "reference": "absolute", "frame_id": "robot_base",
                "position_m": [1.9, 0, 0], "orientation_quat_xyzw": [0, 0, 0, 1]}}
            http_failure = http_command(port, bad_goal)
            assert not http_failure["ok"] and http_failure["status"] == "failed", http_failure
            assert http_failure["error"]["code"] == "unreachable", http_failure
            ws_failure = websocket_command(port, bad_goal)
            assert ws_failure["error"] == http_failure["error"], ws_failure

            base_command = {"type": "base_twist_command@v0.2", "payload": {
                "frame_id": "base_link", "vx_m_s": 0, "vy_m_s": 0,
                "yaw_rate_rad_s": 0, "lease_ms": 100}}
            assert http_command(port, base_command)["status"] == "succeeded"
            gripper = {"type": "gripper_binary_command@v0.2", "payload": {"action": "open"}}
            assert http_command(port, gripper)["status"] == "succeeded"

            proportional = {"type": "gripper_position_command@v0.1",
                            "payload": {"opening_percent": 50}}
            assert http_command(port, proportional)["status"] == "succeeded"
            bad_opening = {"type": "gripper_position_command@v0.1",
                           "payload": {"opening_percent": 101}}
            rejected = http_command(port, bad_opening)
            assert rejected["error"]["code"] == "out_of_range", rejected

            unsupported = http_command(port, {"type": "unknown", "payload": {}})
            assert unsupported["error"]["code"] == "invalid_command", unsupported
        finally:
            process.terminate()
            assert process.wait(timeout=10) == 0


if __name__ == "__main__":
    main()
