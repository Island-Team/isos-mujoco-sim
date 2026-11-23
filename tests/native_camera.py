#!/usr/bin/env python3
"""Selected native camera dimensions reach the strict service's emitted JPEG."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from v2 import request


def main() -> None:
    binary, scene = sys.argv[1:3]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "strict.sock"
        env = {**os.environ, "ISOS_NATIVE_CAMERA_SIZES": json.dumps({
            "cam-0": {"camera_width": 1280, "camera_height": 720},
            "base-0": {},
        })}
        process = subprocess.Popen(
            [binary, "--managed-strict-socket", "--v2-socket", str(path), "--scene", scene],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        try:
            for _ in range(200):
                if path.is_socket():
                    break
                if process.poll() is not None:
                    raise RuntimeError(process.stderr.read().decode())
                time.sleep(0.025)
            assert path.is_socket(), "native service failed to start"
            frame, jpeg = request(path, "camera_capture", node="cam-0")
            assert (frame["width_px"], frame["height_px"]) == (1280, 720), frame
            assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
            health, _ = request(path, "health", node="cam-0")
            assert "virtual-camera-control-v1" in health["features"]
            actuator_health, _ = request(path, "health", node="base-0")
            assert "virtual-camera-control-v1" not in actuator_health["features"]
            control = {"node": "cam-0", "generation_id": health["generation_id"],
                       "session_id": "camera-test", "sequence": 0, "operation": "acquire"}
            pose, _ = request(path, "camera_control", **control)
            control.update(sequence=1, operation="pose", position=pose["position"],
                           yaw_deg=pose["yaw_deg"] + 35, pitch_deg=pose["pitch_deg"])
            updated, _ = request(path, "camera_control", **control)
            assert updated["position"] == pose["position"]
            _, changed = request(path, "camera_capture", node="cam-0")
            assert changed != jpeg, "camera direction did not change rendered pixels"
            control.update(sequence=2, position=[pose["position"][0] + .25, *pose["position"][1:]])
            translated, _ = request(path, "camera_control", **control)
            assert translated["position"] == control["position"]
            _, moved_pixels = request(path, "camera_capture", node="cam-0")
            assert moved_pixels != changed, "camera translation did not change rendered pixels"
            control.update(sequence=3, operation="release")
            released, _ = request(path, "camera_control", **control)
            assert released["yaw_deg"] == updated["yaw_deg"]
            for fields in ({"generation_id": "stale"}, {"pitch_deg": 90},
                           {"position": [1001, 0, 0]}, {"sequence": 0.5},
                           {"node": "arm-0"}):
                try:
                    request(path, "camera_control", **{**control, "operation": "pose", **fields})
                except AssertionError:
                    pass
                else:
                    raise AssertionError(f"invalid camera update accepted: {fields}")

        finally:
            process.send_signal(signal.SIGTERM)
            _, stderr = process.communicate(timeout=15)
            assert process.returncode == 0, stderr.decode()

        for invalid in ({"camera_width": 1280},
                        {"camera_width": 1280.5, "camera_height": 720},
                        {"camera_width": 0, "camera_height": 720}):
            env["ISOS_NATIVE_CAMERA_SIZES"] = json.dumps({"cam-0": invalid})
            failed = subprocess.run(
                [binary, "--managed-strict-socket", "--v2-socket", str(path), "--scene", scene],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10,
                check=False,
            )
            assert failed.returncode == 1, failed.stderr.decode()
            assert not path.exists(), "rejected service left a socket"


if __name__ == "__main__":
    main()
