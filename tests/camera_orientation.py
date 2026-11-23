#!/usr/bin/env python3
"""Real MuJoCo landmarks prove cached spectator pixels and pitch screen direction."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

os.environ.setdefault("MUJOCO_GL", "egl")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mujoco
import numpy as np
from robosuite.utils.binding_utils import MjSim, MjRenderContextOffscreen
from robocasa_core.body import BodyHardware

XML = '''<mujoco><visual><global offwidth="320" offheight="240"/></visual>
<worldbody><light pos="0 0 5"/><geom type="sphere" pos="3 0 1.8" size=".15" rgba="1 0 0 1"/>
<geom type="sphere" pos="3 0 .7" size=".15" rgba="0 0 1 1"/></worldbody></mujoco>'''
sim = MjSim.from_xml_string(XML)
MjRenderContextOffscreen(sim, device_id=-1)
sim.forward()
body = BodyHardware.__new__(BodyHardware)
body._env = SimpleNamespace(sim=sim)
body._camera_sizes = {"robocasa/camera/free": (320, 240)}
body._parts = {"robocasa/camera/free": object()}
body._observation = {"robocasa/camera/free:free": np.zeros((240, 320, 3), dtype=np.uint8)}
body._closed = body._faulted = body._done = False
body._camera_pose = None

def control(pitch):
    body.camera_control({"node": "robocasa/camera/free", "operation": "pose",
                         "position": [0, 0, 1.2], "yaw_deg": 0, "pitch_deg": pitch})
    return body._observation["robocasa/camera/free:free"].copy()

def centroid(image, channel):
    rgb = image.astype(int)
    mask = (rgb[:, :, channel] > 80) & (rgb[:, :, channel] > 2 * rgb[:, :, (channel + 1) % 3]) & (rgb[:, :, channel] > 2 * rgb[:, :, (channel + 2) % 3])
    y, x = np.where(mask)
    assert len(y) > 10, f"missing channel {channel} landmark"
    return [float(x.mean()), float(y.mean())]

try:
    initial = control(0)
    red, blue = centroid(initial, 0), centroid(initial, 2)
    assert red[1] < blue[1], (red, blue, "high red landmark must appear above low blue")
    pitched = control(10)
    red_up = centroid(pitched, 0)
    assert red_up[1] > red[1] + 10, (red, red_up, "pitch up must move landmark down on screen")
    raw = body._render_spectator(320, 240)
    assert abs(pitched.astype(int) - raw[::-1].astype(int)).max() <= 1
    print(json.dumps({"red": red, "blue": blue, "red_after_pitch_up": red_up,
                      "cached_matches_top_down_render": True}, indent=2))
finally:
    sim.free()
