"""Native body velocity and RoboCasa base controller types."""

from .layout import HardwareType, Port

NATIVE_BASE = HardwareType(
  "eos.hardware.base.device@v0.2", "base", ("body_velocity",), "base_velocity",
  (Port("command", "base_twist_command@v0.2", "command"),),
  (Port("observation", "base_state@v0.2", "observation"),),
)
ROBOCASA_BASE = HardwareType(
  "eos.hardware.base.normalized_axes@v0.2", "base", ("normalized_axes",), "base_normalized_axes",
  (Port("command", "normalized_axes_command@v0.2", "command"),
   Port("twist", "base_twist_hold_command@v0.2", "command", standard_only=True)),
  (Port("observation", "pose_state@v0.2", "observation"),),
  standard_capabilities=("body_velocity",), standard_safety_adapter="mujoco_base_normalized_and_twist",
)


def robocasa_base_safety() -> dict:
  return {
    "id": ROBOCASA_BASE.standard_safety_adapter, "kind": ROBOCASA_BASE.group,
    "movement_modes": [*ROBOCASA_BASE.capabilities, *ROBOCASA_BASE.standard_capabilities],
    "supports_stop": True,
  }
