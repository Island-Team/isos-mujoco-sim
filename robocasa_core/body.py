"""Discover supported parts directly from a RoboCasa composite controller.

This adapter deliberately does not use upstream's PandaOmron Gym key converter.
Only robot-prefixed proprioception and selected RGB cameras leave this boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
import hashlib
import json
from typing import Any, Mapping

import numpy as np

from .hardware import HardwareError, Node, _binary, _vector


@dataclass
class Part:
  node: Node
  controller_name: str
  start: int
  end: int
  keys: dict[str, str]
  metadata: dict[str, Any]


def _slug(name: str) -> str:
  return name.replace("_", "-").lower()


class BodyHardware:
  """Serialize access to one raw RoboCasa environment and its discovered body."""

  def __init__(self, env: Any, camera_sizes: dict[str, tuple[int, int]] | None = None,
               *, command_period_s: float | None = None):
    self._env = env
    self._command_period_s = command_period_s
    self._idle_remainder = 0.0
    self._camera_sizes = camera_sizes or {}
    if len(env.robots) != 1:
      raise HardwareError("RoboCasa adapter supports one robot per world")
    self._robot = env.robots[0]
    self._controller = self._robot.composite_controller
    self._parts: dict[str, Part] = {}
    self._pending: dict[str, np.ndarray] = {}
    self._base_twist: tuple[str, np.ndarray, float] | None = None
    self._latched: dict[str, np.ndarray] = {}
    self._observation: dict[str, Any] | None = None
    self._camera_pose: dict[str, Any] | None = None
    self._closed = False
    self._faulted = False
    self._done = False
    self._measurement_time_ns = 0
    self._mode = -1.0
    self._controlled_qpos = sorted({int(index) for controller in self._controller.part_controllers.values()
                                    for index in controller.qpos_index})
    self.warnings: list[str] = []
    self._discover()

  def _discover(self) -> None:
    prefix = self._robot.robot_model.naming_prefix
    arms = set(self._robot.arms)
    for name, controller in self._controller.part_controllers.items():
      start, end = self._controller._action_split_indexes[name]
      width = end - start
      keys: dict[str, str] = {}
      meta: dict[str, Any] = {"controller": type(controller).__name__, "unit": "normalized",
                               "input_min": -1, "input_max": 1,
                               "semantics": "one environment control step; no velocity duration integration"}
      if (name in arms and width == 6 and getattr(controller, "input_type", None) == "delta"
          and getattr(controller, "name", "") == "OSC_POSE"):
        group, label = "arm", f"{_slug(name)}-arm"
        frame = getattr(controller, "input_ref_frame", "")
        if frame not in ("base", "world"):
          self.warnings.append(f"{name}: unknown Cartesian command frame; control omitted")
          continue
        meta["semantics"] += ("; Cartesian translation increments and rotation axis-angle vector "
                               "scaled components, not absolute position or Euler angle targets")
        meta["output_units"] = {"translation": "m", "rotation": "rad"}
        meta.update({"axes": ["dx", "dy", "dz", "droll", "dpitch", "dyaw"],
                     "frame": "robot_base" if frame == "base" else "world",
                     "positive_directions": {"dx": "+X", "dy": "+Y", "dz": "+Z",
                       "droll": "right-hand rotation about X", "dpitch": "right-hand rotation about Y",
                       "dyaw": "right-hand rotation about Z"}})
        for attr in ("output_min", "output_max", "actuator_min", "actuator_max"):
          value = getattr(controller, attr, None)
          if value is not None:
            meta[attr] = np.asarray(value).tolist()
        keys = {"end_effector_position_relative": "@eef_position",
                "end_effector_rotation_relative": "@eef_quat"}

      elif name.endswith("_gripper"):
        arm = name.removesuffix("_gripper")
        group, label = "gripper", f"{_slug(arm)}-gripper"
        base = f"{prefix}{arm}_" if len(arms) > 1 else prefix
        keys = {"gripper_qpos": "@qpos"}
        meta.update({"axes": ["close"], "frame": "joint_local",
                     "positive_directions": {"close": "1 closes; 0 opens"},
                     "semantics": "binary latch mapped to the gripper controller's signed input"})
      elif (name == "base" and width == 3 and getattr(controller, "name", "") == "JOINT_VELOCITY"
            and type(controller).__name__ in ("MobileBaseJointVelocityController", "LegacyMobileBaseJointVelocityController")):
        group, label = "base", "mobile-base"
        keys = {"base_position": f"{prefix}base_pos", "base_rotation": f"{prefix}base_quat"}
        meta.update({"axes": ["x", "y", "yaw"], "frame": "base_link",
                     "positive_directions": {"x": "+X in base frame", "y": "+Y in base frame",
                                              "yaw": "right-hand rotation about base Z"}})
      elif (name == "torso" and width == 1 and getattr(controller, "input_type", None) == "delta"
            and getattr(controller, "name", "") == "JOINT_POSITION"):
        group, label = "torso", "torso"
        meta.update({"axes": ["lift"], "frame": "joint_local",
                     "positive_directions": {"lift": "positive controller joint direction; see joint_axis"}})
        # A torso may be prismatic or revolute: preserve actual joint type and axis.
        keys = {"joint_positions": "@qpos"}
        joints = getattr(controller, "qpos_index", [])
        meta["qpos_indices"] = np.asarray(joints).reshape(-1).tolist()
      else:
        self.warnings.append(f"{name}: unsupported {type(controller).__name__} ({width} axes); omitted")
        continue
      for attr in ("output_min", "output_max", "actuator_min", "actuator_max"):
        value = getattr(controller, attr, None)
        if value is not None:
          meta[attr] = np.asarray(value).tolist()
      meta["mapping"] = ("normalized base input uses controller frame transform and actuator bias/weight"
                         if group == "base" else "controller output_min/output_max scaling")
      meta["command_step_ms"] = self.command_step_ms
      if group == "arm" and type(self._controller).__name__ == "HybridMobileBase":
        meta["mode_schema"] = {"type": "object", "additionalProperties": False,
          "required": ["mode"], "properties": {"mode": {"enum": ["0", "1"]}}}
        meta["mode_description"] = "0: arm goals follow achieved pose; 1: goals follow desired pose while base moves"
      if group == "gripper":
        meta["command_schema"] = {"type": "object", "additionalProperties": False,
          "required": ["action"], "properties": {"action": {"enum": ["open", "close"]}}}
      else:
        meta["command_schema"] = {"type": "object", "additionalProperties": False,
          "required": ["axes", "lease_ms"], "properties": {
            "axes": {"type": "object", "additionalProperties": False,
              "required": meta["axes"], "properties": {
                axis: {"type": "number", "minimum": -1, "maximum": 1} for axis in meta["axes"]}},
            "lease_ms": {"type": "integer", "minimum": math.ceil(self.command_step_ms), "maximum": 1000}}}
        meta["stop_payload"] = {"axes": dict.fromkeys(meta["axes"], 0),
                                "lease_ms": math.ceil(self.command_step_ms)}
      meta["joint_axes"] = [self._env.sim.model.jnt_axis[index].tolist()
                              for index in controller.joint_index]
      meta["joint_types"] = [int(self._env.sim.model.jnt_type[index])
                              for index in controller.joint_index]
      meta["joint_names"] = [self._env.sim.model.joint_id2name(index) for index in controller.joint_index]
      meta["qpos_indices"] = np.asarray(controller.qpos_index).reshape(-1).tolist()
      if any(kind not in (2, 3) for kind in meta["joint_types"]):
        self.warnings.append(f"{name}: unsupported non-scalar joint observation; channels omitted")
      if group == "torso":
        meta["positive_directions"]["lift"] = (
          f"positive joint displacement along local axis {meta['joint_axes'][0]}"
          if meta["joint_types"][0] == 2 else
          f"right-hand joint rotation about local axis {meta['joint_axes'][0]}")
      node = Node(group, label, ("command",), tuple(keys))
      self._parts[node.id] = Part(node, name, start, end, keys, meta)
    for camera in self._env.sim.model.camera_names:
      label = _slug(camera.removeprefix(prefix))
      node = Node("camera", label, observations=(label,), unit="RGB8")
      if node.id not in self._camera_sizes:
        continue
      self._parts[node.id] = Part(node, "", 0, 0, {label: f"{camera}_image"},
                                  {"frame": camera, "unit": "RGB8", "axes": [], "view_role": "agent"})

    if "robocasa/camera/free" in self._camera_sizes:
      node = Node("camera", "free", observations=("free",), unit="RGB8")
      self._parts[node.id] = Part(node, "", 0, 0, {"free": "free_image"},
        {"frame": "free", "unit": "RGB8", "axes": [], "view_role": "spectator"})

    for missing in sorted(set(self._camera_sizes) - set(self._parts)):
      self.warnings.append(f"{missing}: selected camera absent; omitted")

  @property
  def catalog(self) -> tuple[Node, ...]:
    return tuple(part.node for part in self._parts.values())

  measurement_clock = "simulation"

  @property
  def measurement_time_ns(self) -> int:
    self._ready()
    return self._measurement_time_ns

  def _record_measurement_time(self) -> None:
    seconds = float(self._env.sim.data.time)
    if not math.isfinite(seconds) or seconds < 0:
      raise HardwareError("simulation measurement clock unavailable")
    self._measurement_time_ns = round(seconds * 1_000_000_000)

  @property
  def command_step_ms(self) -> float:
    period = self._command_period_s
    value = (self._env.control_timestep if period is None else period) * 1000
    if not math.isfinite(value) or value <= 0:
      raise HardwareError("invalid command timestep")
    return value

  def manifest(self) -> dict[str, Any]:
    parts = []
    for part in self._parts.values():
      fields = [
        key for key in part.keys
        if self._observation is not None
        and (part.node.group == "camera" or f"{part.node.id}:{key}" in self._observation)
      ]
      parts.append({
        "id": part.node.id, "role": part.node.group,
        "can_control": bool(part.node.commands),
        "can_observe": bool(part.keys) and len(fields) == len(part.keys),
        "observation_fields": fields, **part.metadata,
      })
    return {"robot": type(self._robot.robot_model).__name__, "parts": parts,
            "warnings": self.warnings[:64]}

  def manifest_digest(self) -> str:
    encoded = json.dumps(self.manifest(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()

  def _ready(self) -> None:
    if self._closed or self._faulted or self._done or self._observation is None:
      raise HardwareError("hardware is not ready; reset the environment")

  def reset(self, seed: int) -> Mapping[str, Any]:
    if self._closed:
      raise HardwareError("hardware is closed")
    self._faulted = True
    self._observation = None
    self._pending.clear()
    self._base_twist = None
    self._latched.clear()
    self._idle_remainder = 0.0
    self._mode = -1.0
    self._env.rng = np.random.default_rng(seed)
    self._observation = self._filter(self._env.reset())
    self._record_measurement_time()
    self._faulted = self._done = False
    return self.observe()

  def control(self, device_id: str, payload: Mapping[str, Any]) -> None:
    self._ready()
    part = self._parts.get(device_id)
    if part is None or not part.node.commands:
      raise HardwareError("device has no control interface")
    if part.node.group == "arm" and set(payload) == {"mode"}:
      if "base_mode" not in self._controller._action_split_indexes:
        # HybridMobileBase reserves its last action for mode, outside part splits.
        if type(self._controller).__name__ != "HybridMobileBase":
          raise HardwareError("control mode unavailable")
      self._mode = 1.0 if _binary(payload["mode"], "mode") else -1.0
      return
    if part.node.group == "arm" and set(payload) == {"position", "rotation"}:
      action = np.concatenate((_vector(payload["position"], (3,), "position"),
                               _vector(payload["rotation"], (3,), "rotation")))
    elif part.node.group == "gripper" and set(payload) == {"close"}:
      action = np.full(part.end - part.start,
                       1.0 if _binary(payload["close"], "close") else -1.0)
    elif part.node.group in ("base", "torso") and set(payload) == {"motion"}:
      action = _vector(payload["motion"], (part.end - part.start,), "motion")
    else:
      raise HardwareError("unsupported control fields")
    if part.node.group == "base":
      self._base_twist = None
    self._pending[device_id] = action

  def base_twist(self, device_id: str, velocity: Any, lease_ms: int | None = None,
                 *, max_hold_ms: int = 1000) -> None:
    self._ready()
    part = self._parts.get(device_id)
    if part is None or part.node.group != "base":
      raise HardwareError("base twist requires a discovered mobile base")
    controller = self._controller.part_controllers[part.controller_name]
    # The qualified planar controller rotates its input before actuator scaling.
    # Equal planar scales preserve that rotation in SI units.
    scale = np.array([1.0, 1.0, 1.5])
    if not (np.array_equal(controller.actuator_min, -scale)
            and np.array_equal(controller.actuator_max, scale)):
      raise HardwareError("base controller has no qualified SI velocity mapping")
    if (not isinstance(velocity, list) or len(velocity) != 3
        or any(type(value) not in (int, float) or not math.isfinite(value) for value in velocity)
        or math.hypot(*velocity[:2]) > scale[0] or abs(velocity[2]) > scale[2]):
      raise HardwareError("invalid base twist")
    if type(max_hold_ms) is not int or not 1 <= max_hold_ms <= 1000:
      raise HardwareError("invalid base twist hold limit")
    if lease_ms is None:
      lease_ms = max_hold_ms
    if type(lease_ms) is not int or not self.command_step_ms <= lease_ms <= max_hold_ms:
      raise HardwareError("base twist lease must cover one control step")
    action = np.asarray(velocity) / scale
    self._pending.pop(device_id, None)
    self._base_twist = (device_id, action, time.monotonic() + lease_ms / 1000) if action.any() else None

  def _camera_frame(self, part: Part) -> np.ndarray:
    width, height = self._camera_sizes[part.node.id]
    if part.metadata.get("view_role") == "spectator":
      value = self._render_spectator(width, height)
    else:
      value = self._env.sim.render(width=width, height=height, camera_name=part.metadata["frame"])
    value = np.asarray(value)
    if value.ndim != 3 or value.shape[-1] != 3 or value.dtype != np.uint8:
      raise HardwareError("invalid RGB observation")
    return value[::-1].copy()

  def _filter(self, raw: Mapping[str, Any], *, capture_cameras: bool = True) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for part in self._parts.values():
      if part.node.group == "camera":
        if capture_cameras:
          result[f"{part.node.id}:{next(iter(part.keys))}"] = self._camera_frame(part)
        continue
      for field, key in tuple(part.keys.items()):
        if key in ("@eef_position", "@eef_quat"):
          from robosuite.utils.transform_utils import mat2quat
          arm = part.controller_name
          controller = self._controller.part_controllers[arm]
          site = self._robot.eef_site_id[arm]
          position = np.asarray(self._env.sim.data.site_xpos[site])
          orientation = np.asarray(self._env.sim.data.site_xmat[site]).reshape(3, 3)
          if part.metadata["frame"] == "robot_base":
            position = controller.origin_ori.T @ (position - controller.origin_pos)
            orientation = controller.origin_ori.T @ orientation
          raw = dict(raw)
          raw[key] = position if key == "@eef_position" else mat2quat(orientation)
        if key == "@qpos":
          raw = dict(raw)
          raw[key] = np.asarray(self._env.sim.data.qpos)[part.metadata["qpos_indices"]]
        if key not in raw:
          warning = f"{part.node.id}: missing observation {key}; field omitted"
          if warning not in self.warnings and len(self.warnings) < 64:
            self.warnings.append(warning)
          continue
        value = np.asarray(raw[key])
        if not np.issubdtype(value.dtype, np.number) or not np.all(np.isfinite(value)):
          raise HardwareError("invalid proprioception")
        result[f"{part.node.id}:{field}"] = value.copy()
    return result

  def _render_spectator(self, width: int, height: int):
    import mujoco
    context = self._env.sim._render_context_offscreen
    saved = mujoco.MjvCamera()
    fields = ("type", "fixedcamid", "trackbodyid", "orthographic",
              "distance", "azimuth", "elevation")
    for field in fields:
      setattr(saved, field, getattr(context.cam, field))
    saved.lookat[:] = context.cam.lookat
    try:
      mujoco.mjv_defaultFreeCamera(self._env.sim.model._model, context.cam)
      if self._camera_pose is not None:
        pose = self._camera_pose
        yaw, pitch = np.radians([pose["yaw_deg"], pose["pitch_deg"]])
        context.cam.azimuth = pose["yaw_deg"]
        context.cam.elevation = pose["pitch_deg"]
        context.cam.distance = 1
        context.cam.lookat[:] = np.asarray(pose["position"]) + [
          math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)]
      return self._env.sim.render(width=width, height=height, camera_name=None)
    finally:
      for field in fields:
        setattr(context.cam, field, getattr(saved, field))
      context.cam.lookat[:] = saved.lookat

  def supports_camera_control(self, device: str) -> bool:
    return device == "robocasa/camera/free"

  def camera_control(self, request: Mapping[str, Any]) -> dict[str, Any]:
    self._ready()
    if not self.supports_camera_control(request.get("node")):
      raise HardwareError("camera is not controllable")
    if request.get("operation") not in ("acquire", "pose", "release"):
      raise HardwareError("invalid camera control operation")
    if request.get("operation") == "pose":
      supplied = request.get("position")
      if (not isinstance(supplied, (list, tuple)) or len(supplied) != 3
          or any(type(value) not in (int, float) for value in supplied)):
        raise HardwareError("invalid camera position")
      try:
        position = np.asarray(supplied, dtype=float)
      except (TypeError, ValueError) as error:
        raise HardwareError("invalid camera position") from error
      if position.shape != (3,) or not np.isfinite(position).all():
        raise HardwareError("invalid camera position")
      yaw, pitch = request.get("yaw_deg"), request.get("pitch_deg")
      if (np.any(np.abs(position) > 1000) or type(yaw) not in (int, float)
          or type(pitch) not in (int, float) or not math.isfinite(yaw)
          or not math.isfinite(pitch) or abs(yaw) > 360000 or abs(pitch) > 89):
        raise HardwareError("camera pose exceeds bounds")
      self._camera_pose = {"position": position.tolist(), "yaw_deg": yaw, "pitch_deg": pitch}
      # Capture owns rendering. Invalidate only the spectator frame for the next observe.
      self._observation.pop(f"{request['node']}:free", None)
    if self._camera_pose is None:
      import mujoco
      camera = mujoco.MjvCamera()
      mujoco.mjv_defaultFreeCamera(self._env.sim.model._model, camera)
      yaw, pitch = np.radians([camera.azimuth, camera.elevation])
      position = np.asarray(camera.lookat) - camera.distance * np.asarray([
        math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
      return {"position": position.tolist(), "yaw_deg": camera.azimuth, "pitch_deg": camera.elevation}
    return dict(self._camera_pose)

  def observe(self) -> Mapping[str, Any]:
    self._ready()
    return {key: value.copy() for key, value in self._observation.items()}

  def status(self, device_id: str) -> Mapping[str, Any]:
    self._ready()
    part = self._parts.get(device_id)
    if part is None:
      raise HardwareError("unknown status device")
    if part.node.group == "camera":
      field = next(iter(part.keys))
      key = f"{device_id}:{field}"
      if key not in self._observation:
        self._observation[key] = self._camera_frame(part)
    values = {field: self._observation[f"{device_id}:{field}"].copy()
              for field in part.keys if f"{device_id}:{field}" in self._observation}
    if not values:
      raise HardwareError("status unavailable for device")
    return values

  def channels(self, device_id: str) -> list[dict[str, Any]]:
    self._ready()
    part = self._parts[device_id]
    controller = self._controller.part_controllers[part.controller_name]
    positions = np.asarray(self._env.sim.data.qpos)[controller.qpos_index]
    names = part.metadata["joint_names"]
    kinds = part.metadata["joint_types"]
    if len(names) != len(positions) or any(kind not in (2, 3) for kind in kinds):
      raise HardwareError("joint channels unavailable")
    return [{"name": name, "value": float(value), "unit": "m" if kind == 2 else "rad"}
            for name, value, kind in zip(names, positions, kinds)]

  def step(self) -> Mapping[str, Any]:
    self._advance(capture_cameras=True)
    return self.observe()

  def advance(self) -> None:
    """Advance managed physics and sample joints without rendering cameras."""
    self._advance(capture_cameras=False)

  def advance_idle(self) -> None:
    """Sample a managed idle tick without consuming a queued command."""
    if self._pending:
      raise HardwareError("idle step would consume a pending command")
    self._advance(capture_cameras=False, idle=True)

  def _step_environment(self, action: np.ndarray, idle: bool):
    if self._command_period_s is None:
      return self._env.step(action)
    # robosuite truncates control_timestep / model_timestep. Carry fractional
    # idle steps so 45 ticks still integrate a whole simulated second.
    nominal = self._env.control_timestep
    period = self._command_period_s
    if idle:
      physics = self._env.model_timestep
      steps = nominal / physics + self._idle_remainder
      count = round(steps)
      if count < 1 or int(count * physics / physics) != count:
        raise HardwareError("unsupported idle physics timestep")
      self._idle_remainder = steps - count
      period = count * physics
    try:
      self._env.control_timestep = period
      return self._env.step(action)
    finally:
      self._env.control_timestep = nominal

  def _advance(self, *, capture_cameras: bool, idle: bool = False) -> None:
    self._ready()
    action = np.zeros(self._controller.action_limits[0].shape, dtype=np.float64)
    for name, controller in self._controller.part_controllers.items():
      start, end = self._controller._action_split_indexes[name]
      kind = getattr(controller, "name", "")
      if name.endswith("_gripper"):
        continue  # Explicit binary latch is filled below.
      if getattr(controller, "input_type", "delta") == "absolute":
        # This pinned controller assigns absolute action directly to goal_qpos.
        # Other controllers may scale/clip, so unknown absolute semantics reject.
        if kind != "JOINT_POSITION" or getattr(controller, "impedance_mode", "fixed") != "fixed":
          raise HardwareError("unsupported absolute controller cannot prove neutral hold")
        indices = getattr(controller, "qpos_index", [])
        current = np.asarray(self._env.sim.data.qpos)[indices]
        if current.shape != (end - start,) or not np.all(np.isfinite(current)):
          raise HardwareError("absolute controller measured hold unavailable")
        action[start:end] = current
      elif kind not in ("OSC_POSE", "JOINT_POSITION", "JOINT_VELOCITY", "JOINT_TORQUE"):
        raise HardwareError("unsupported controller cannot prove neutral action")
      elif type(controller).__name__ in ("MobileBaseJointVelocityController", "LegacyMobileBaseJointVelocityController"):
        if not np.allclose(np.asarray(controller.actuator_min) + np.asarray(controller.actuator_max),
                           0, rtol=0, atol=1e-12):
          raise HardwareError("base actuator bias makes zero input non-neutral")
      elif hasattr(controller, "scale_action"):
        zero = np.asarray(controller.scale_action(np.zeros(end - start)))
        if not np.allclose(zero, 0, rtol=0, atol=1e-12):
          raise HardwareError("controller zero input is not a neutral action")
    pending, self._pending = self._pending, {}
    if self._base_twist is not None:
      device_id, action_value, expires = self._base_twist
      if time.monotonic() < expires:
        pending[device_id] = action_value
      else:
        self._base_twist = None
    for identity, part in self._parts.items():
      if not part.node.commands:
        continue
      if part.node.group == "gripper":
        self._latched[identity] = pending.get(identity, self._latched.get(identity, -np.ones(part.end - part.start)))
      action[part.start:part.end] = pending.get(identity, self._latched.get(identity, 0))
    if type(self._controller).__name__ == "HybridMobileBase":
      action[-1] = self._mode
    try:
      raw, _, done, _ = self._step_environment(action, idle)
      self._observation = self._filter(raw, capture_cameras=capture_cameras)
      self._record_measurement_time()
      self._done = bool(done)
    except Exception:
      self._faulted = True
      self._observation = None
      raise

  def stop_motion(self) -> bool:
    self._ready()
    self._pending.clear()
    self._base_twist = None
    self._mode = -1.0
    # Prove actual commanded joints settled, including control-only torso joints.
    prior = np.asarray(self._env.sim.data.qpos)[self._controlled_qpos].copy()
    stable = 0
    for _ in range(24):
      self.advance()
      current = np.asarray(self._env.sim.data.qpos)[self._controlled_qpos].copy()
      stable = stable + 1 if np.allclose(current, prior, rtol=0, atol=1e-4) else 0
      if stable >= 2:
        return True
      prior = current
    return False

  def close(self) -> None:
    if not self._closed:
      self._env.close()
      self._closed = True
      self._pending.clear()
      self._base_twist = None
      self._observation = None
