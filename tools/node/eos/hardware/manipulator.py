"""Native joint/pose control and the RoboCasa Cartesian controller."""

from .layout import HardwareType, Port

NATIVE_MANIPULATOR = HardwareType(
  "eos.hardware.manipulator.device@v0.2", "manipulator", ("joint_positions",),
  "manipulator_joint_position",
  (Port("command", "joint_position_command@v0.2", "command"),
   Port("pose", "end_effector_pose_command@v0.1", "command", standard_only=True)),
  (Port("observation", "joint_state@v0.2", "observation"),
   Port("end_effector_pose", "pose_state@v0.2", "observation", standard_only=True)),
  standard_capabilities=("end_effector_pose",), standard_safety_adapter="manipulator_joint_and_pose",
)
ROBOCASA_MANIPULATOR = HardwareType(
  "eos.hardware.manipulator.normalized_cartesian@v0.2", "manipulator", ("normalized_cartesian",),
  "manipulator_normalized_cartesian",
  (Port("command", "normalized_axes_command@v0.2", "command"),
   Port("mode", "control_mode_command@v0.2", "command")),
  (Port("observation", "pose_state@v0.2", "observation"),),
)
