"""Declarative EOS node types and graph set shipped with the MuJoCo package."""

import argparse
import re

if __package__:
  from .node.eos import hardware
else:
  from node.eos import hardware


CAMERA = hardware.CAMERA.id
PACKAGE_VERSION = "0.2.8"
CAMERA_DEFAULTS = hardware.CAMERA_DEFAULTS


def candidate_version(value: str = "") -> str:
  """Validate source candidate versions; IsOS owns publication tag admission."""
  version = value or PACKAGE_VERSION
  if not re.fullmatch(r"0\.2\.(?:0|[1-9][0-9]*)", version):
    raise ValueError("version must be canonical 0.2.x")
  if tuple(map(int, version.split("."))) < tuple(map(int, PACKAGE_VERSION.split("."))):
    raise ValueError(f"this source supports current interfaces; choose {PACKAGE_VERSION} or later")
  return version


def contributions(version: str = PACKAGE_VERSION) -> dict:
  """Package presets contain devices; IsOS activates their service implicitly."""
  version = candidate_version(version)
  package = {"id": "island/mujoco-sim", "version": version}
  definitions = [hardware.camera_definition(), hardware.camera_control_definition(), *(node.definition() for node in hardware.ACTUATOR_TYPES)]
  native = (
    ("front", hardware.CAMERA, "cam-0", ["jpeg"], 30.0, 12582912),
    ("front-control", hardware.CAMERA_CONTROL, "cam-0", ["camera_control"], 0.0, 0),
    ("drive", hardware.NATIVE_BASE, "base-0", ["body_velocity"], 50.0, 65536),
    ("arm", hardware.NATIVE_MANIPULATOR, "arm-0", ["joint_positions"], 50.0, 65536),
    ("gripper", hardware.GRIPPER, "gripper-0", ["binary"], 50.0, 65536),
  )
  robocasa = (
    ("free", hardware.CAMERA, "robocasa/camera/free", ["jpeg"], 30.0, 20 * 1024 * 1024),
    ("free-control", hardware.CAMERA_CONTROL, "robocasa/camera/free", ["camera_control"], 0.0, 0),
    ("left", hardware.CAMERA, "robocasa/camera/agentview-left", ["jpeg"], 30.0, 20 * 1024 * 1024),
    ("right", hardware.CAMERA, "robocasa/camera/agentview-right", ["jpeg"], 30.0, 20 * 1024 * 1024),
    ("wrist", hardware.CAMERA, "robocasa/camera/eye-in-hand", ["jpeg"], 30.0, 20 * 1024 * 1024),
    ("mobile", hardware.ROBOCASA_BASE, "robocasa/base/mobile-base", ["normalized_axes"], 50.0, 65536),
    ("right-arm", hardware.ROBOCASA_MANIPULATOR, "robocasa/arm/right-arm", ["normalized_cartesian"], 50.0, 65536),
    ("hand", hardware.GRIPPER, "robocasa/gripper/right-gripper", ["binary"], 50.0, 65536),
    ("lift", hardware.TORSO, "robocasa/torso/torso", ["normalized_axes"], 50.0, 65536),
  )

  def profile(ref: str, kind: str, type_id: str, device: str, capabilities: list[str],
              rate: float, size: int, service: str) -> dict:
    item = {
      "id": ref, "node_type": type_id, "label": device,
      "description": f"{service} {kind} device", "frame_id": device,
      "capabilities": capabilities, "references": [], "package": package,
      "adapter": {"type": "mujoco-v2", "package": package,
                  "settings": {"service_instance": service, "device_id": device}},
      "health_timing": {"poll_interval_ms": 100, "stale_after_ms": 500},
      "observation": {"max_rate_hz": rate, "max_payload_bytes": size},
    }
    if type_id == hardware.CAMERA_CONTROL.id:
      item.pop("observation")
    elif kind == "camera":
      item["settings"] = dict(CAMERA_DEFAULTS)
    if service == "native" and kind == "manipulator":
      item["joint_names"] = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
                             "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
    if kind == "base":
      item["frame_id"] = "base_link" if service == "native" else "world"
    elif kind == "manipulator":
      item["frame_id"] = "robot_base"
    if kind != "camera":
      mode = capabilities[0]
      limits = {
        "body_velocity": {"max_linear_m_s": 1.0, "max_angular_rad_s": 1.5,
                          "max_velocity_lease_ms": 1000},
        "joint_positions": {"max_joint_position_rad": 3.14},
        "normalized_axes": {"max_velocity_lease_ms": 1000},
        "normalized_cartesian": {"max_velocity_lease_ms": 1000},
        "binary": {},
      }[mode]
      modes = [mode]
      if service == "native" and kind == "manipulator":
        modes.append("end_effector_pose")
        limits["max_end_effector_translation_m"] = 2.0
        item["capabilities"] = [*item["capabilities"], "end_effector_pose"]
      item["movement"] = {"modes": modes, "limits": limits}
    return item

  def preset(name: str, devices: tuple) -> dict:
    labels = {
      "native": ({"en": "Native robot", "cn": "原生机器人"},
                 {"en": "MuJoCo scene camera, base, arm and gripper", "cn": "MuJoCo 场景相机、底盘、机械臂和夹爪"}),
      "robocasa": ({"en": "RoboCasa robot", "cn": "RoboCasa 机器人"},
                   {"en": "RoboCasa cameras, mobile base, arm, gripper and torso", "cn": "RoboCasa 相机、移动底盘、机械臂、夹爪和躯干"}),
    }
    return {"id": name, "label": labels[name][0], "description": labels[name][1],
            "parameters": {}, "nodes": [
      {"ref": ref, "core": "eos", "layer": "hardware", "group": node_type.group,
       "profile": profile(ref, node_type.group, node_type.id, device, caps, rate, size, name)}
      for ref, node_type, device, caps, rate, size in devices]}

  return {
    "processes": [],
    "node_types": definitions,
    "safety_adapters": [hardware.robocasa_base_safety()],
    "adapter_families": [{
      "id": "mujoco-v2", "device_kinds": ["camera", "base", "manipulator", "gripper", "torso"],
      "transport": "unix_socket",
      "description": "IsOS-supervised native MuJoCo or isolated RoboCasa hardware service",
      "supported_primitives": [],
    }],
    "runtime_services": [
      {"id": "native", "entrypoint": "bin/eos-mujoco-sim",
       "args": ["--managed-strict-socket", "--v2-socket", "${socket}",
                "--scene", "${resource.scene.path}"],
       "required_node_settings": {CAMERA: ["camera_width", "camera_height"]},
       "requirements": [{"path": "${config.host.mujoco_root}/lib/libmujoco.so.3.3.1", "kind": "file"}],
       "environment": [{"name": "LD_LIBRARY_PATH",
                        "value": "${config.host.mujoco_root}/lib"},
                       {"name": "ISOS_NATIVE_CAMERA_SIZES", "value": "${selected_nodes.settings_json}"}],
       "resources": [{"setting": "scene", "kind": "scene",
                      "descriptor": "package-resources.json"}],
       "config_service_type": "native", "node_types": sorted({node_type.id for _, node_type, *_ in native})},
      {"id": "robocasa", "entrypoint": "bin/robocasa-worker",
       "args": ["--socket", "${socket}"], "config_service_type": "robocasa",
       "requirements": [{"path": "${config.host.python_interpreter}", "kind": "file"},
                        {"path": "${config.host.robocasa_assets}", "kind": "directory"}],
       "required_node_settings": {CAMERA: ["camera_width", "camera_height"]},

       "environment": [
         {"name": "ISOS_PACKAGE_PYTHON", "value": "${config.host.python_interpreter}"},
         {"name": "ISOS_ROBOCASA_ASSETS", "value": "${config.host.robocasa_assets}"},
         {"name": "ISOS_ROBOCASA_ROBOT", "value": "${config.service.robot}"},
         {"name": "ISOS_ROBOCASA_TASK", "value": "${config.service.task}"},
         {"name": "ISOS_ROBOCASA_RENDER_BACKEND", "value": "${config.service.render_backend}"},
         {"name": "ISOS_ROBOCASA_SEED", "value": "${config.service.seed}"},
         {"name": "ISOS_ROBOCASA_CAMERA_SIZES", "value": "${selected_nodes.settings_json}"},
         {"name": "ISOS_PACKAGE_GENERATION", "value": "${generation_id}"},
       ],
       "node_types": sorted({node_type.id for _, node_type, *_ in robocasa})},
    ],
    "node_sets": [preset("native", native), preset("robocasa", robocasa)],
  }


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description="Select an unpublished package candidate version")
  parser.add_argument("version", nargs="?", default="")
  args = parser.parse_args()
  try:
    print(candidate_version(args.version))
  except ValueError as error:
    parser.error(str(error))
