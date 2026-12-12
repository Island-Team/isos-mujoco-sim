"""RoboCasa torso control and measured joint-local channels."""

from .layout import HardwareType, Port

TORSO = HardwareType(
  "eos.hardware.torso.normalized_axes@v0.2", "torso", ("normalized_axes",), "torso_normalized_axes",
  (Port("command", "normalized_axes_command@v0.2", "command"),),
  (Port("observation", "joint_channels@v0.1", "observation", standard_only=True),),
)
