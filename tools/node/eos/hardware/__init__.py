"""Package-contributed node types in the EOS hardware layer."""

from .base import NATIVE_BASE, ROBOCASA_BASE, robocasa_base_safety
from .camera import CAMERA, CAMERA_CONTROL, CAMERA_DEFAULTS, camera_control_definition, camera_definition
from .gripper import GRIPPER
from .manipulator import NATIVE_MANIPULATOR, ROBOCASA_MANIPULATOR
from .torso import TORSO

ACTUATOR_TYPES = (NATIVE_BASE, NATIVE_MANIPULATOR, ROBOCASA_BASE, ROBOCASA_MANIPULATOR, GRIPPER, TORSO)
