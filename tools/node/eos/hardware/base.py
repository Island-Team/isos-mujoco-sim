"""Native body velocity and RoboCasa base controller types."""

from .layout import HardwareType, Port

NATIVE_BASE = HardwareType(
  "eos.hardware.base.device@v0.2", "base", ("body_velocity",), "base_velocity",
  (Port("command", "base_twist_command@v0.2", "command"),),
  (Port("observation", "base_state@v0.2", "observation"),),
)
ROBOCASA_BASE = HardwareType(
  "eos.hardware.base.normalized_axes@v0.2", "base", ("normalized_axes", "body_velocity"), "mujoco_base_normalized_and_twist",
  (Port("command", "normalized_axes_command@v0.2", "command"),
   Port("twist", "base_twist_hold_command@v0.2", "command")),
  (Port("observation", "pose_state@v0.2", "observation"),),
)


def robocasa_base_safety() -> dict:
  return {
    "id": ROBOCASA_BASE.safety_adapter, "kind": ROBOCASA_BASE.group,
    "movement_modes": list(ROBOCASA_BASE.capabilities),
    "supports_stop": True,
  }
