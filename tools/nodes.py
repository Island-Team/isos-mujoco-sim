"""Declarative EOS node types and graph set shipped with the MuJoCo package."""

import argparse
import re

if __package__:
  from .node.eos import hardware
else:
  from node.eos import hardware


BACKEND = "eos.process.mujoco.simulator@v0.2"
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


def standard_hardware(version: str) -> bool:
  return tuple(int(part) for part in version.split(".")) >= (0, 2, 8)


def per_camera_size(version: str) -> bool:
  return tuple(int(part) for part in version.split(".")) >= (0, 2, 5)


def robocasa_jpeg(version: str) -> bool:
  return tuple(int(part) for part in version.split(".")) >= (0, 2, 7)


def node_type(id: str, layer: str, kind: str, lifecycle: str,
              capabilities: list[str], inputs: list[dict], outputs: list[dict],
              settings: list[dict] | None = None,
              safety_adapter_type: str | None = None) -> dict:
  return {
    "id": id,
    "core": "eos",
    "layer": layer,
    "group": "mujoco",
    "kind": kind,
    "lifecycle": lifecycle,
    "capabilities": capabilities,
    "settings": settings or [],
    "inputs": inputs,
    "outputs": outputs,
    "safety_adapter_type": safety_adapter_type,
  }


def setting(name: str, data_type: str, required: bool = False,
            description: str | None = None, selector: dict | None = None) -> dict:
  result = {"name": name, "data_type": data_type, "required": required}
  if description is not None:
    result["description"] = description
  if selector is not None:
    result["selector"] = selector
  return result


def hardware_profile(id: str, type_id: str, label: str, description: str,
                     frame_id: str, capabilities: list[str], device_id: str,
                     max_rate_hz: float, max_payload_bytes: int, version: str) -> dict:
  return {
    "id": id,
    "node_type": type_id,
    "label": label,
    "description": description,
    "frame_id": frame_id,
    "capabilities": capabilities,
    "references": ["@simulator"],
    "adapter": {
      "type": "mujoco-v2",
      "package": {"id": "island/mujoco-sim", "version": version},
      "settings": {
        "backend": "@simulator",
        "socket_path": "${socket}",
        "simulator_node": device_id,
        "device_id": device_id,
      },
    },
    "health_timing": {"poll_interval_ms": 100, "stale_after_ms": 500},
    "observation": {"max_rate_hz": max_rate_hz, "max_payload_bytes": max_payload_bytes},
  }


def contributions(version: str = PACKAGE_VERSION) -> dict:
  if version != "0.2.0":
    return full_hardware_contributions(version)
  camera = hardware_profile(
    "front", CAMERA, "Front JPEG camera", "MuJoCo JPEG camera frame",
    "front_camera_optical", ["jpeg"], "${camera_device}", 30.0, 12582912, version,
  )
  current = node_type(
    BACKEND, "process", "software", "process", ["process"], [],
    [],
    [setting("scene", "string", True, "Stable verified scene ID",
             {"provider": "package", "resource": "scene", "package_from": "node.package"}),
     setting("socket", "string", True, "Owner-only simulator Unix socket path"),
     setting("env", "string_table", description="Simulator child environment references"),
     setting("start_timeout_ms", "positive_integer",
             description="Simulator readiness deadline in milliseconds")],
  )
  current["implementation"] = {"kind": "managed_process", "interface": "mujoco-v2",
                               "version": "1", "lifecycle_adapter": "mujoco-v2"}
  current["description"] = (
    "Starts one verified MuJoCo scene as an EOS-owned simulator child and supplies "
    "only the graph-declared simulated devices."
  )
  return {
    "processes": [{
      "node_type": BACKEND,
      "entrypoint": "bin/eos-mujoco-sim",
      "args": ["--managed-strict-socket", "--v2-socket", "${socket}",
               "--scene", "${resource.scene.path}"],
      "lifecycle_adapter": "mujoco-v2",
      "resources": [{"setting": "scene", "kind": "scene",
                     "descriptor": "package-resources.json"}],
      "host_inputs": [{"name": "MUJOCO_ROOT", "kind": "directory",
                       "required": True}],
    }],
    "node_types": [
      current,
    ],
    "safety_adapters": [],
    "adapter_families": [{
      "id": "mujoco-v2",
      "device_kinds": ["camera", "base", "manipulator"],
      "transport": "unix_socket",
      "description": "EOS-owned MuJoCo simulator socket adapter for camera, base, and manipulator devices",
      "supported_primitives": [],
    }],
    "node_sets": [{
      "id": "sim-hardware",
      "parameters": {
        "scene": {"type": "string", "default": "pick-place"},
        "camera_device": {"type": "string", "default": "cam-0"},
        "socket": {"type": "string"},
      },
      "nodes": [
        {"ref": "simulator", "core": "eos", "layer": "process", "group": "mujoco",
         "profile": {
           "id": "simulator", "node_type": BACKEND, "label": "MuJoCo simulator",
           "description": "EOS-owned simulator child from the verified package",
           "capabilities": ["process"],
           "settings": {"scene": "${scene}", "socket": "${socket}"},
         }},
        {"ref": "front", "core": "eos", "layer": "hardware", "group": "camera",
         "profile": camera},
      ],
    }],
  }


def full_hardware_contributions(version: str) -> dict:
  """Package presets contain devices; IsOS activates their service implicitly."""
  package = {"id": "island/mujoco-sim", "version": version}
  standard = standard_hardware(version)
  camera_sizes = per_camera_size(version)
  definitions = [
    hardware.camera_definition(standard, camera_sizes),
    *(node.definition(standard) for node in hardware.ACTUATOR_TYPES),
  ]
  native = (
    ("front", hardware.CAMERA, "cam-0", ["jpeg"], 30.0, 12582912),
    ("drive", hardware.NATIVE_BASE, "base-0", ["body_velocity"], 50.0, 65536),
    ("arm", hardware.NATIVE_MANIPULATOR, "arm-0", ["joint_positions"], 50.0, 65536),
    ("gripper", hardware.GRIPPER, "gripper-0", ["binary"], 50.0, 65536),
  )
  robocasa_camera = ["jpeg"] if robocasa_jpeg(version) else ["rgb8"]
  robocasa = (
    ("left", hardware.CAMERA, "robocasa/camera/agentview-left", list(robocasa_camera), 30.0, 20 * 1024 * 1024),
    ("right", hardware.CAMERA, "robocasa/camera/agentview-right", list(robocasa_camera), 30.0, 20 * 1024 * 1024),
    ("wrist", hardware.CAMERA, "robocasa/camera/eye-in-hand", list(robocasa_camera), 30.0, 20 * 1024 * 1024),
    ("mobile", hardware.ROBOCASA_BASE, "robocasa/base/mobile-base", ["normalized_axes"], 50.0, 65536),
    ("right-arm", hardware.ROBOCASA_MANIPULATOR, "robocasa/arm/right-arm", ["normalized_cartesian"], 50.0, 65536),
    ("hand", hardware.GRIPPER, "robocasa/gripper/right-gripper", ["binary"], 50.0, 65536),
    ("lift", hardware.TORSO, "robocasa/torso/torso", ["normalized_axes"], 50.0, 65536),
  )

  if standard:
    robocasa = (("free", hardware.CAMERA, "robocasa/camera/free", ["jpeg"],
                 30.0, 20 * 1024 * 1024),) + robocasa

  def profile(ref: str, kind: str, type_id: str, device: str, capabilities: list[str],
              rate: float, size: int, service: str) -> dict:
    item = hardware_profile(ref, type_id, device, f"{service} {kind} device", device,
                            capabilities, device, rate, size, version)
    if kind == "camera" and standard:
      item["observation"]["max_payload_bytes"] = 4 * 1024 * 1024
    item["package"] = package
    item["references"] = []
    item["adapter"]["settings"] = {"service_instance": service, "device_id": device}
    if kind == "camera" and camera_sizes:
      item["settings"] = {"camera_width": 1280, "camera_height": 720}
    if kind == "camera":
      if standard:
        item["settings"] = dict(CAMERA_DEFAULTS)
      else:
        item["adapter"]["settings"]["frequency_hz"] = rate
    if service == "native" and kind == "manipulator":
      item["joint_names"] = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint",
                             "wrist_1_joint", "wrist_2_joint", "wrist_3_joint"]
    if standard:
      if kind == "base":
        item["frame_id"] = "base_link" if service == "native" else "world"
      elif kind == "manipulator":
        item["frame_id"] = "robot_base"
    if kind == "torso" and not standard:
      item.pop("observation", None)
    if kind != "camera":
      mode = capabilities[0]
      limits = {
        "body_velocity": {"max_linear_m_s": 1.0, "max_angular_rad_s": 1.5,
                          "max_velocity_lease_ms": 1000},
        "joint_positions": {"max_joint_position_rad": 3.14, "max_joint_speed_rad_s": 1.0},
        "normalized_axes": {"max_velocity_lease_ms": 1000},
        "normalized_cartesian": {"max_velocity_lease_ms": 1000},
        "binary": {},
      }[mode]
      if standard and mode == "joint_positions":
        limits.pop("max_joint_speed_rad_s")
      modes = [mode]
      if standard and service == "native" and kind == "manipulator":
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
    "safety_adapters": [hardware.robocasa_base_safety()] if standard else [],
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
       **({"required_node_settings": {CAMERA: ["camera_width", "camera_height"]}}
          if camera_sizes else {}),
       "requirements": [{"path": "${config.host.mujoco_root}/lib/libmujoco.so.3.3.1", "kind": "file"}],
       "environment": [{"name": "LD_LIBRARY_PATH",
                        "value": "${config.host.mujoco_root}/lib"},
                       *([{"name": "ISOS_NATIVE_CAMERA_SIZES", "value": "${selected_nodes.settings_json}"}]
                         if camera_sizes else [])],
       "resources": [{"setting": "scene", "kind": "scene",
                      "descriptor": "package-resources.json"}],
       "config_service_type": "native", "node_types": sorted({node_type.id for _, node_type, *_ in native})},
      {"id": "robocasa", "entrypoint": "bin/robocasa-worker",
       "args": ["--socket", "${socket}"], "config_service_type": "robocasa",
       "requirements": [{"path": "${config.host.python_interpreter}", "kind": "file"},
                        {"path": "${config.host.robocasa_assets}", "kind": "directory"}],
       **({"required_node_settings": {CAMERA: ["camera_width", "camera_height"]}}
          if camera_sizes else {}),

       "environment": [
         {"name": "ISOS_PACKAGE_PYTHON", "value": "${config.host.python_interpreter}"},
         {"name": "ISOS_ROBOCASA_ASSETS", "value": "${config.host.robocasa_assets}"},
         {"name": "ISOS_ROBOCASA_ROBOT", "value": "${config.service.robot}"},
         {"name": "ISOS_ROBOCASA_TASK", "value": "${config.service.task}"},
         {"name": "ISOS_ROBOCASA_RENDER_BACKEND", "value": "${config.service.render_backend}"},
         {"name": "ISOS_ROBOCASA_SEED", "value": "${config.service.seed}"},
         *([{"name": "ISOS_ROBOCASA_CAMERA_SIZES", "value": "${selected_nodes.settings_json}"}]
           if camera_sizes else [
             {"name": "ISOS_ROBOCASA_CAMERA_WIDTH", "value": "${config.service.camera_width}"},
             {"name": "ISOS_ROBOCASA_CAMERA_HEIGHT", "value": "${config.service.camera_height}"}]),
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
