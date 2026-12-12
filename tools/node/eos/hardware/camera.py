"""Camera capability and node settings; pose events use EOS camera admission."""

from .layout import HardwareType, Port

CAMERA = HardwareType(
  "eos.hardware.camera.device@v0.2", "camera", ("jpeg", "rgb8"), None, (),
  (Port("frame", "image_frame@v0.2", "image"),),
)
CAMERA_DEFAULTS = {"camera_width": 1280, "camera_height": 720,
                   "jpeg_quality": 80, "capture_frequency_hz": 30}


def camera_definition(standard: bool, per_camera_size: bool) -> dict:
  definition = CAMERA.definition(standard)
  definition["outputs"][0]["frequency_hz"] = 30.0
  if standard:
    definition["inputs"] = [{
      "name": "control", "data_type": "camera_control@v0.1", "required": False,
      "description": "Admitted spectator pose updates handled by the EOS camera service owner",
      "transport": "in_process", "delivery_mode": "event", "data_class": "event",
      "contract": {"owner": "isos", "id": "camera_control@v0.1", "version": "0.1"},
    }]
  if per_camera_size:
    definition["settings"] = [
      {"name": name, "data_type": "positive_integer", "required": standard,
       "min": 64, "max": 2048, "unit": "px",
       **({"default": CAMERA_DEFAULTS[name]} if standard else {}),
       "description": f"Camera {axis} in pixels; takes effect on the next Run"}
      for name, axis in (("camera_width", "width"), ("camera_height", "height"))
    ]
  if standard:
    definition["settings"] += [
      {"name": "jpeg_quality", "data_type": "positive_integer", "required": False,
       "default": CAMERA_DEFAULTS["jpeg_quality"], "min": 1, "max": 100,
       "description": "JPEG quality; lower values reduce bandwidth"},
      {"name": "capture_frequency_hz", "data_type": "positive_integer", "required": False,
       "default": CAMERA_DEFAULTS["capture_frequency_hz"], "min": 1, "max": 60, "unit": "Hz",
       "description": "EOS camera capture cadence; rendering may run slower"},
    ]
  return definition
