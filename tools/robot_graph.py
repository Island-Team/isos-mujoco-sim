#!/usr/bin/env python3
"""Generate hardware graph bindings and model controls from a live robot manifest.

This is an operator preparation tool. It creates and closes a private episode;
its output is a discovery fragment or saved graph to review, never actuator authority.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import hashlib
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.nodes import PACKAGE_VERSION, CAMERA_DEFAULTS, contributions
from tools.robocasa_worker import CAMERA_NODES, create_hardware


def build_graph(manifest: dict, instance: str = "primary", camera_size=(CAMERA_DEFAULTS["camera_width"], CAMERA_DEFAULTS["camera_height"])) -> dict:
    declaration = contributions()
    definitions = {node["id"]: node for node in declaration["node_types"]}
    preset = next(preset for preset in declaration["node_sets"] if preset["id"] == "robocasa")
    templates = {}
    spectator_control = None
    for node in preset["nodes"]:
        group, profile = node["group"], node["profile"]
        if profile["node_type"] == "eos.hardware.camera.control@v0.2":
            spectator_control = profile
            continue
        previous = templates.get(group)
        if previous is not None and previous["node_type"] != profile["node_type"]:
            raise ValueError(f"RoboCasa preset has multiple node types for discovered group {group}")
        templates[group] = profile
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    manifest_digest = hashlib.sha256(encoded).hexdigest()
    prefix = f"eos/{instance}/"
    dispatcher = prefix + "dispatcher/parts/control"
    nodes, hardware, controls, members, bindings = {}, {}, [], [], []
    next_slot = {}
    for part in sorted(manifest["parts"], key=lambda part: part["id"]):
        role = part["role"]
        group = "manipulator" if role == "arm" else role
        if group not in templates:
            continue
        name = part["id"].split("/")[-1]
        path = prefix + f"hardware/{group}/{name}"
        profile = deepcopy(templates[group])
        definition = definitions[profile["node_type"]]
        profile.pop("id", None)
        profile["label"] = name
        profile["description"] = f"Discovered {manifest['robot']} {role}"
        slot = next_slot.get(role, 0)
        next_slot[role] = slot + 1
        hardware_id = f"{role}-{slot}"
        resource_name = f"{role}_{slot}"
        profile["hardware_id"] = hardware_id
        adapter = profile["adapter"]
        adapter["settings"].pop("device_id", None)
        hardware[hardware_id] = {
            "eos_instance": instance,
            "package": deepcopy(adapter["package"]),
            "service_instance": adapter["settings"]["service_instance"],
            "device_id": part["id"],
        }
        profile["adapter"]["settings"]["robot_manifest_digest"] = manifest_digest
        profile["inputs"] = {}
        if role == "camera":
            profile["settings"].update({"camera_width": camera_size[0], "camera_height": camera_size[1]})
            profile["frame_id"] = part["frame"]
        elif role == "arm":
            profile["frame_id"] = part["frame"]
        elif role == "torso":
            profile["frame_id"] = "joint_local"
        elif role == "gripper":
            profile["frame_id"] = "joint_local"
        if not part["can_observe"]:
            profile.pop("observation", None)
        if part["can_observe"]:
            if role != "camera":
                profile["adapter"]["settings"]["frequency_hz"] = 10.0
            # Discovery uses the standard primary output, regardless of port order.
            output, data_class = ("frame", "image") if role == "camera" else ("observation", "observation")
            observation = next((port for port in definition["outputs"]
                                if port["name"] == output and port["data_class"] == data_class), None)
            if observation is None:
                raise ValueError(f"{definition['id']} has no observation output for {part['id']}")
            members.append({"id": resource_name, "hardware_id": hardware_id, "node": path,
                            "port": observation["name"], "type_id": observation["data_type"],
                            **({"view_role": part.get("view_role", "agent")} if role == "camera" else {})})
        if part["can_control"]:
            # Bind only the standard command input. Alternate actuator services
            # such as mode and twist require a deliberate graph selection.
            endpoint = next((endpoint for endpoint in definition.get("endpoints", [])
                             if endpoint["role"] == "service" and endpoint["input"] == "command"), None)
            if endpoint is None:
                raise ValueError(f"{definition['id']} has no command service for {part['id']}")
            command = endpoint["input"]
            port = name.replace("-", "_")
            bindings.append({"port": port, "hardware_node": path, "hardware_input": command})
            profile["inputs"][command] = {"node": dispatcher, "output": port}
            control = {"id": hardware_id, "part": hardware_id, "node": "eos/" + path.removeprefix(prefix),
                       "port": command, "dispatcher": "eos/" + dispatcher.removeprefix(prefix), "part_port": port,
                       "schema": part["command_schema"], "description": part["semantics"],
                       "units": part["unit"], "frame": part["frame"],
                       "positive_directions": part["positive_directions"],
                       "prerequisites": [resource_name] if part["can_observe"] else []}
            if "stop_payload" in part:
                control["stop_payload"] = part["stop_payload"]
            control["description"] += "; " + part.get("mapping", "") + "; output/actuator bounds=" + json.dumps(
                {key: part[key] for key in ("output_min", "output_max", "actuator_min", "actuator_max") if key in part},
                separators=(",", ":"))
            if "output_units" in part:
                control["description"] += "; physical output units=" + json.dumps(part["output_units"], separators=(",", ":"))
            controls.append(control)
        nodes[path] = profile
        if spectator_control and role == "camera" and part["id"] == spectator_control["adapter"]["settings"]["device_id"]:
            control = deepcopy(spectator_control)
            control.pop("id", None)
            control["hardware_id"] = hardware_id
            control["adapter"]["settings"].pop("device_id")
            control["adapter"]["settings"]["robot_manifest_digest"] = manifest_digest
            nodes[prefix + "hardware/camera/free-control"] = control
    nodes[dispatcher] = {"node_type": "eos.dispatcher.parts.control_event@v0.2", "inputs": {},
                         "label": "Discovered robot body Dispatcher", "settings": {"parts": bindings}}
    return {"nodes": nodes, "hardware": hardware, "capabilities": {"controls": controls},
            "members": members, "robot_manifest": manifest, "robot_manifest_digest": manifest_digest,
            "package": {"id": "island/mujoco-sim", "version": PACKAGE_VERSION}}


def build_saved_graph(fragment: dict, *, robot_id: str, instance: str,
                      isos_min_inclusive: str, isos_max_exclusive: str) -> dict:
    """Wrap discovered nodes for review; validation/Apply remain owner operations.

    Version bounds deliberately require explicit numeric release versions. The
    discovery metadata stays in the default fragment, outside the saved graph.
    """
    for label, value in (("robot_id", robot_id), ("instance", instance)):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", value):
            raise ValueError(f"{label} must be a canonical 1–48 character identifier")
    bounds = []
    for value in (isos_min_inclusive, isos_max_exclusive):
        if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", value):
            raise ValueError("IsOS bounds must be numeric major.minor.patch release versions")
        bounds.append(tuple(map(int, value.split("."))))
    if bounds[0] >= bounds[1]:
        raise ValueError("IsOS minimum must be less than the exclusive maximum")
    nodes = deepcopy(fragment["nodes"])
    if any(not path.startswith(f"eos/{instance}/") for path in nodes):
        raise ValueError("fragment nodes must belong to the selected EOS instance")
    package = fragment["package"]
    return {
        "version": "0.2.2",
        "robot": {"id": robot_id, "name": fragment["robot_manifest"]["robot"],
                  "hardware": deepcopy(fragment.get("hardware", {}))},
        "eos_instances": {instance: {}},
        "requirements": {
            "isos_min_inclusive": isos_min_inclusive,
            "isos_max_exclusive": isos_max_exclusive,
            "packages": {package["id"]: package["version"]},
        },
        "nodes": nodes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--robot", default="PandaOmron")
    parser.add_argument("--task", default="CloseFridge")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--assets", required=True)
    parser.add_argument("--instance", default="primary")
    parser.add_argument("--camera", action="append", help="selected robocasa/camera/device ID; repeatable")
    parser.add_argument("--camera-size", type=int, default=None)
    parser.add_argument("--camera-width", type=int)
    parser.add_argument("--camera-height", type=int)
    parser.add_argument("--saved-graph", action="store_true",
                        help="emit a complete saved graph instead of discovery metadata")
    parser.add_argument("--robot-id", default="robot", help="saved graph robot identity")
    parser.add_argument("--isos-min", help="inclusive numeric IsOS release bound; required with --saved-graph")
    parser.add_argument("--isos-max", help="exclusive numeric IsOS release bound; required with --saved-graph")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.saved_graph and (args.isos_min is None or args.isos_max is None):
        parser.error("--saved-graph requires --isos-min and --isos-max")
    if not args.saved_graph and (args.isos_min is not None or args.isos_max is not None):
        parser.error("--isos-min and --isos-max require --saved-graph")
    if args.saved_graph:
        # Reject invalid envelope options before opening a simulator episode.
        try:
            build_saved_graph({"nodes": {}, "package": {"id": "island/mujoco-sim", "version": PACKAGE_VERSION},
                               "robot_manifest": {"robot": args.robot}},
                              robot_id=args.robot_id, instance=args.instance,
                              isos_min_inclusive=args.isos_min, isos_max_exclusive=args.isos_max)
        except ValueError as error:
            parser.error(str(error))
    width, height = args.camera_width or args.camera_size or CAMERA_DEFAULTS["camera_width"], args.camera_height or args.camera_size or CAMERA_DEFAULTS["camera_height"]
    if not 64 <= width <= 2048 or not 64 <= height <= 2048 or not 0 <= args.seed <= 4294967295:
        parser.error("camera-size must be 64–2048 and seed uint32")
    sizes = {device: (width, height) for device in (args.camera or CAMERA_NODES)}
    hardware = create_hardware(args.task, args.seed, args.assets, width,
                               height, robot=args.robot, camera_sizes=sizes)
    try:
        result = build_graph(hardware.manifest(), args.instance, (width, height))
        if args.saved_graph:
            result = build_saved_graph(result, robot_id=args.robot_id, instance=args.instance,
                                       isos_min_inclusive=args.isos_min, isos_max_exclusive=args.isos_max)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    finally:
        hardware.close()


if __name__ == "__main__":
    main()
