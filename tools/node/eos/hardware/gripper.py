"""Binary gripper control and measured opening."""

from .layout import HardwareType, Port

GRIPPER = HardwareType(
  "eos.hardware.gripper.binary@v0.2", "gripper", ("binary",), "gripper_binary",
  (Port("command", "gripper_binary_command@v0.2", "command"),),
  (Port("observation", "gripper_state@v0.2", "observation"),),
)
