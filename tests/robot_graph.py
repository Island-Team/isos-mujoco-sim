#!/usr/bin/env python3
"""Saved graph preparation checks; no simulator assets or owner launch required."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.nodes import contributions
from tools.robot_graph import build_graph, build_saved_graph


class SavedGraphTests(unittest.TestCase):
    contract_root = None

    def fragment(self):
        return build_graph({"robot": "TestRobot", "parts": [
            {"id": "robocasa/camera/free", "role": "camera", "frame": "camera_optical",
             "can_observe": True, "can_control": False},
            {"id": "robocasa/gripper/hand", "role": "gripper", "frame": "joint_local",
             "can_observe": True, "can_control": True, "command_schema": {},
             "semantics": "Open or close", "unit": "binary", "positive_directions": {}},
        ]}, instance="secondary")

    def saved(self, fragment=None, **overrides):
        options = dict(robot_id="test-robot", instance="secondary",
                       isos_min_inclusive="0.2.2", isos_max_exclusive="0.2.3")
        options.update(overrides)
        return build_saved_graph(fragment or self.fragment(), **options)

    def test_saved_graph_retains_pins_and_dispatcher_without_discovery_metadata(self):
        fragment = self.fragment()
        before = deepcopy(fragment)
        graph = self.saved(fragment)
        self.assertEqual(fragment, before)
        self.assertEqual(set(graph), {"version", "robot", "eos_instances", "requirements", "nodes"})
        self.assertEqual(graph["version"], "0.2.2")
        self.assertEqual(graph["robot"]["id"], "test-robot")
        self.assertEqual(graph["robot"]["name"], "TestRobot")
        self.assertEqual(graph["eos_instances"], {"secondary": {}})
        self.assertEqual(graph["requirements"]["packages"],
                         {fragment["package"]["id"]: fragment["package"]["version"]})
        for path, node in graph["nodes"].items():
            self.assertTrue(path.startswith("eos/secondary/"))
            self.assertNotIn("id", node)
            if "adapter" in node:
                self.assertEqual(node["package"], fragment["package"])
                self.assertEqual(node["adapter"]["package"], fragment["package"])
        registry = graph["robot"]["hardware"]
        self.assertEqual(registry["gripper-0"]["device_id"], "robocasa/gripper/hand")
        self.assertEqual(registry["camera-0"]["eos_instance"], "secondary")
        self.assertEqual(fragment["capabilities"]["controls"][0]["prerequisites"], ["gripper_0"])
        self.assertEqual({member["id"]: member["hardware_id"] for member in fragment["members"]},
                         {"camera_0": "camera-0", "gripper_0": "gripper-0"})
        for node in graph["nodes"].values():
            if "adapter" in node:
                self.assertIn(node["hardware_id"], registry)
                self.assertNotIn("device_id", node["adapter"]["settings"])
        dispatcher = graph["nodes"]["eos/secondary/dispatcher/parts/control"]
        self.assertEqual(dispatcher["node_type"], "eos.dispatcher.parts.control_event@v0.2")
        self.assertEqual(dispatcher["settings"]["parts"][0]["hardware_node"],
                         "eos/secondary/hardware/gripper/hand")
        graph["nodes"].clear()
        self.assertEqual(fragment, before)

    def test_discovery_selects_standard_primary_ports_regardless_of_declaration_order(self):
        declaration = contributions()
        gripper = next(node for node in declaration["node_types"] if node["kind"] == "gripper")
        gripper["endpoints"].insert(0, {"role": "service", "input": "alternate"})
        gripper["outputs"][0]["data_type"] = "joint_channels@v0.1"
        gripper["outputs"].insert(0, {"name": "alternate", "data_class": "observation"})
        with patch("tools.robot_graph.contributions", return_value=declaration):
            fragment = self.fragment()

        node = fragment["nodes"]["eos/secondary/hardware/gripper/hand"]
        dispatcher = fragment["nodes"]["eos/secondary/dispatcher/parts/control"]
        self.assertEqual(node["inputs"], {
            "command": {"node": "eos/secondary/dispatcher/parts/control", "output": "hand"},
        })
        self.assertEqual(dispatcher["settings"]["parts"][0]["hardware_input"], "command")
        self.assertEqual(fragment["capabilities"]["controls"][0]["port"], "command")
        member = next(member for member in fragment["members"] if member["hardware_id"] == "gripper-0")
        self.assertEqual((member["port"], member["type_id"]), ("observation", "joint_channels@v0.1"))

    def test_discovery_rejects_ambiguous_types_in_one_hardware_group(self):
        declaration = contributions()
        preset = next(group for group in declaration["node_sets"] if group["id"] == "robocasa")
        preset["nodes"][0]["profile"]["node_type"] = "eos.hardware.camera.other@v0.2"
        with patch("tools.robot_graph.contributions", return_value=declaration):
            with self.assertRaisesRegex(ValueError, "multiple node types for discovered group camera"):
                self.fragment()

    def test_rejects_bad_identity_version_range_and_instance_mismatch(self):
        for overrides in ({"robot_id": "bad/id"}, {"instance": ""}, {"instance": "primary"},
                          {"isos_min_inclusive": "0.2"}, {"isos_max_exclusive": "0.2.2"},
                          {"isos_max_exclusive": "0.1.9"}, {"isos_min_inclusive": "00.2.3"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.saved(**overrides)

    def test_cli_requires_explicit_bounds_before_opening_hardware(self):
        command = [sys.executable, str(ROOT / "tools/robot_graph.py"), "--saved-graph",
                   "--assets", "/does-not-exist", "--output", "/does-not-exist/output.json"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires --isos-min and --isos-max", result.stderr)

    def test_nodes_validate_against_selected_canonical_contract(self):
        if self.contract_root is None:
            self.skipTest("supply --isos-root to check canonical node schema")
        import jsonschema
        schema = json.loads((self.contract_root / "contract/foundation/schemas/graph/saved-node-instance.v3.schema.json").read_text())
        for node in self.saved()["nodes"].values():
            jsonschema.Draft202012Validator(schema).validate(node)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isos-root", type=Path)
    args, remaining = parser.parse_known_args()
    SavedGraphTests.contract_root = args.isos_root
    unittest.main(argv=[sys.argv[0], *remaining])
