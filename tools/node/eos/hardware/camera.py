"""Camera capability and node settings; pose events use EOS camera admission."""

from .layout import HardwareType, Port

CAMERA = HardwareType(
  "eos.hardware.camera.device@v0.2", "camera", ("jpeg", "rgb8"), None, (),
  (Port("frame", "image_frame@v0.2", "image"),),
)
CAMERA_CONTROL = HardwareType(
  "eos.hardware.camera.control@v0.2", "camera", ("camera_control",), None, (), (),
)
CAMERA_DEFAULTS = {"camera_width": 1280, "camera_height": 720,
                   "jpeg_quality": 80, "capture_frequency_hz": 30, "frame_encoding": "jpeg"}


def camera_definition() -> dict:
  definition = CAMERA.definition()
  definition["interaction_roles"] = ["publisher"]
  definition["settings"] = [
    {"name": name, "data_type": "positive_integer", "required": True,
     "min": 64, "max": 2048, "unit": "px",
     "default": CAMERA_DEFAULTS[name],
     "description": f"Camera {axis} in pixels; takes effect on the next Run"}
    for name, axis in (("camera_width", "width"), ("camera_height", "height"))
  ]
  definition["settings"] += [
    {"name": "frame_encoding", "data_type": "string", "required": False,
     "default": CAMERA_DEFAULTS["frame_encoding"], "choices": ["jpeg", "rgb8"],
     "description": "Camera output encoding. RGB8 is available for RoboCasa."},
    {"name": "jpeg_quality", "data_type": "positive_integer", "required": False,
     "default": CAMERA_DEFAULTS["jpeg_quality"], "min": 1, "max": 100,
     "description": "JPEG quality; lower values reduce bandwidth"},
    {"name": "capture_frequency_hz", "data_type": "positive_integer", "required": False,
     "default": CAMERA_DEFAULTS["capture_frequency_hz"], "min": 1, "max": 60, "unit": "Hz",
     "description": "EOS camera capture cadence; rendering may run slower"},
  ]
  return definition


def camera_control_definition() -> dict:
  definition = CAMERA_CONTROL.definition()
  definition["description"] = "MuJoCo virtual camera pose control"
  definition["interaction_roles"] = ["subscriber"]
  definition["inputs"] = [{
    "name": "control", "data_type": "camera_control@v0.1", "required": False,
    "description": "Admitted spectator pose updates handled by the EOS camera service owner",
    "transport": "unix_socket", "delivery_mode": "event", "data_class": "event",
    "contract": {"owner": "isos", "id": "camera_control@v0.1", "version": "0.1"},
  }]
  return definition
