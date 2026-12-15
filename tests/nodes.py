#!/usr/bin/env python3
"""Check the packaged node set before IsOS performs full graph admission."""

from pathlib import Path
import json
import sys
import tomllib
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from nodes import contributions, candidate_version, PACKAGE_VERSION  # noqa: E402


class NodeContributionTests(unittest.TestCase):
  def test_candidate_version_rejects_historical_and_noncanonical_versions(self) -> None:
    self.assertEqual(candidate_version(), PACKAGE_VERSION)
    for value in ("0.2.0", "0.2.1", "0.2.7", "0.2.08", "0.3.0", "bad"):
      with self.subTest(value=value), self.assertRaises(ValueError):
        candidate_version(value)

  def test_current_camera_sizes_are_explicitly_required(self) -> None:
    contract = contributions()
    camera = next(item for item in contract["node_types"] if item["id"] ==
                  "eos.hardware.camera.device@v0.2")
    fields = {field["name"]: field for field in camera["settings"]}
    self.assertTrue(fields["camera_width"]["required"])
    self.assertTrue(fields["camera_height"]["required"])
    self.assertEqual({name: field["default"] for name, field in fields.items()},
                     {"camera_width": 1280, "camera_height": 720, "frame_encoding": "jpeg", "jpeg_quality": 80,
                      "capture_frequency_hz": 30.0})
    presets = [node["profile"] for group in contract["node_sets"] for node in group["nodes"]
               if node["profile"]["node_type"] == "eos.hardware.camera.device@v0.2"]
    for profile in presets:
      self.assertEqual(profile["settings"], {name: field["default"] for name, field in fields.items()})
      self.assertNotIn("frequency_hz", profile["adapter"]["settings"])
    self.assertFalse(any(item.get("extensions") for item in contract["node_types"]))

  def test_robocasa_config_requires_runtime_values_with_bounded_seed(self) -> None:
    root = Path(__file__).resolve().parents[1]
    descriptor = json.loads((root / "config/package-config.json").read_text())
    section = next(item for item in descriptor["sections"] if item["id"] == "services.robocasa")
    fields = {item["name"]: item for item in section["fields"]}
    self.assertTrue(all(field["required"] for field in fields.values()))
    self.assertEqual((fields["seed"]["min"], fields["seed"]["max"], fields["seed"]["default"]),
                     (0, 4294967295, 42))

  def test_robocasa_setup_is_declared_and_packaged(self) -> None:
    root = Path(__file__).resolve().parents[1]
    descriptor = json.loads((root / "config/package-config.json").read_text())
    setup = descriptor["setup"]
    self.assertEqual(setup["service"], "robocasa")
    self.assertEqual(set(setup["outputs"]), {"robocasa_assets", "python_interpreter"})
    fields = {field["name"]: field["type"] for section in descriptor["sections"]
              if section["id"] == "host" for field in section["fields"]}
    self.assertEqual([fields[name] for name in setup["outputs"]], ["directory", "file"])
    self.assertTrue((root / "tools/package_robocasa_setup.sh").is_file())

  def test_package_selectors_match_verified_resources_and_defaults(self) -> None:
    root = Path(__file__).resolve().parents[1]
    descriptor = json.loads((root / "config/package-config.json").read_text())
    sections = {section["id"]: section for section in descriptor["sections"]}
    config = tomllib.loads((root / "config/package.toml").read_text())
    resources = json.loads((root / "tests/fixtures/scene_catalog/target-descriptor.json").read_text())
    scene = next(field for field in sections["services.native"]["fields"]
                 if field["name"] == "scene")
    task = next(field for field in sections["services.robocasa"]["fields"]
                if field["name"] == "task")
    renderer = next(field for field in sections["services.robocasa"]["fields"]
                    if field["name"] == "render_backend")
    self.assertEqual({option["value"] for option in renderer["options"]}, {"egl", "glx-software"})
    self.assertEqual(renderer["default"], "glx-software")
    self.assertEqual(renderer["default"], config["services"]["robocasa"]["render_backend"])
    for field in (scene, task, renderer):
      self.assertEqual(field["type"], "enum")
      self.assertEqual(len({option["value"] for option in field["options"]}),
                       len(field["options"]))
      for option in field["options"]:
        self.assertTrue(option["label"]["en"])
        self.assertTrue(option["label"]["cn"])
    self.assertEqual({option["value"] for option in scene["options"]},
                     {item["id"] for item in resources["scenes"]})
    self.assertEqual([option["value"] for option in task["options"]], ["CloseFridge"])
    self.assertEqual(scene["default"], config["services"]["native"]["scene"])
    self.assertEqual(task["default"], config["services"]["robocasa"]["task"])

  def test_user_camera_configuration_defaults_and_bounds(self) -> None:
    root = Path(__file__).resolve().parents[1]
    descriptor = json.loads((root / "config/package-config.json").read_text())
    section = next(item for item in descriptor["sections"] if item["id"] == "services.robocasa")
    fields = {item["name"]: item for item in section["fields"]}
    template = tomllib.loads((root / "config/package.toml").read_text())["services"]["robocasa"]
    for name in ("camera_width", "camera_height"):
      self.assertNotIn(name, fields)
      self.assertNotIn(name, template)
    contract = contributions()
    camera = next(item for item in contract["node_types"] if item["id"] == "eos.hardware.camera.device@v0.2")
    for field in camera["settings"]:
      if field["name"] not in ("camera_width", "camera_height"):
        continue
      self.assertEqual((field["data_type"], field["min"], field["max"], field["unit"]),
                       ("positive_integer", 64, 2048, "px"))
    presets = [node["profile"] for group in contract["node_sets"] if group["id"] == "robocasa"
               for node in group["nodes"] if node["profile"]["node_type"] == "eos.hardware.camera.device@v0.2"]
    self.assertEqual(len(presets), 4)
    for profile in presets:
      self.assertEqual((profile["settings"]["camera_width"], profile["settings"]["camera_height"]), (1280, 720))

  def test_robocasa_service_receives_configured_camera_size(self) -> None:
    contract = contributions()
    service = next(item for item in contract["runtime_services"] if item["id"] == "robocasa")
    environment = {item["name"]: item["value"] for item in service["environment"]}
    self.assertEqual(environment["ISOS_ROBOCASA_CAMERA_SIZES"], "${selected_nodes.settings_json}")
    self.assertEqual(service["required_node_settings"],
                     {"eos.hardware.camera.device@v0.2": ["camera_width", "camera_height"]})

  def test_native_service_receives_configured_camera_size(self) -> None:
    contract = contributions()
    native = next(item for item in contract["runtime_services"] if item["id"] == "native")
    environment = {item["name"]: item["value"] for item in native["environment"]}
    self.assertEqual(environment["ISOS_NATIVE_CAMERA_SIZES"], "${selected_nodes.settings_json}")
    self.assertEqual(native["required_node_settings"],
                     {"eos.hardware.camera.device@v0.2": ["camera_width", "camera_height"]})
    camera = next(node["profile"] for node_set in contract["node_sets"]
                  if node_set["id"] == "native" for node in node_set["nodes"]
                  if node["group"] == "camera")
    self.assertEqual((camera["settings"]["camera_width"], camera["settings"]["camera_height"]), (1280, 720))

  def test_robocasa_service_requires_prepared_host_paths(self) -> None:
    services = {item["id"]: item for item in contributions()["runtime_services"]}
    self.assertEqual(services["robocasa"]["requirements"], [
      {"path": "${config.host.python_interpreter}", "kind": "file"},
      {"path": "${config.host.robocasa_assets}", "kind": "directory"},
    ])
    self.assertNotIn("python_interpreter", str(services["native"]))

  def test_full_hardware_cameras_allow_2048_rgb_payload(self) -> None:
    contract = contributions()
    cameras = [node["profile"] for node_set in contract["node_sets"]
               for node in node_set["nodes"] if node["profile"]["id"] in ("left", "right", "wrist")]
    self.assertEqual(len(cameras), 3)
    for profile in cameras:
      self.assertEqual(profile["observation"]["max_payload_bytes"], 20 * 1024 * 1024)

  def test_current_camera_ports_and_capture_schedule_match_eos(self) -> None:
    contract = contributions()
    camera = next(node for node in contract["node_types"] if node["id"] == "eos.hardware.camera.device@v0.2")
    self.assertEqual(camera["outputs"][0]["data_class"], "image")
    self.assertNotIn("frequency_hz", camera["outputs"][0])
    for node_set in contract["node_sets"]:
      for node in node_set["nodes"]:
        if node["profile"]["node_type"] == camera["id"]:
          self.assertEqual(node["profile"]["settings"]["capture_frequency_hz"], 30.0)

  def test_capture_and_control_share_service_and_device_without_sharing_ports(self):
    contract = contributions()
    for case in ("native", "robocasa"):
      preset = next(item for item in contract["node_sets"] if item["id"] == case)
      ref = "front" if case == "native" else "free"
      capture = next(node["profile"] for node in preset["nodes"] if node["ref"] == ref)
      control = next(node["profile"] for node in preset["nodes"] if node["ref"] == f"{ref}-control")
      self.assertEqual(capture["adapter"], control["adapter"])
      self.assertNotIn("observation", control)
      self.assertNotIn("movement", control)
      service = next(item for item in contract["runtime_services"] if item["id"] == case)
      self.assertIn(control["node_type"], service["node_types"])
      self.assertNotIn(control["node_type"], service["required_node_settings"])
    capture = next(node for node in contract["node_types"] if node["id"] == capture["node_type"])
    self.assertEqual(capture["inputs"], [])

  def test_patch_release_uses_exact_package_pin(self) -> None:
    contract = contributions("0.2.11")
    for node in contract["node_sets"][0]["nodes"]:
      self.assertEqual(node["profile"]["package"],
                       {"id": "island/mujoco-sim", "version": "0.2.11"})
      adapter = node["profile"].get("adapter")
      if adapter:
        self.assertEqual(adapter["package"],
                         {"id": "island/mujoco-sim", "version": "0.2.11"})
      if node["profile"]["node_type"] == "eos.hardware.camera.device@v0.2":
        self.assertEqual(node["profile"]["capabilities"], ["jpeg"])

  def test_current_hardware_types_are_package_declared(self) -> None:
    contract = contributions()
    definitions = {node["id"]: node for node in contract["node_types"]}
    self.assertEqual(len(definitions), 8)
    referenced = {node["profile"]["node_type"]
                  for node_set in contract["node_sets"] for node in node_set["nodes"]}
    self.assertEqual(referenced, set(definitions))
    for node_set in contract["node_sets"]:
      for node in node_set["nodes"]:
        definition = definitions[node["profile"]["node_type"]]
        self.assertEqual((definition["core"], definition["layer"], definition["group"]),
                         (node["core"], node["layer"], node["group"]))
        self.assertEqual(definition["implementation"],
                         {"kind": "native_plugin", "abi": "isos_node_v2",
                          "library": "lib/libmujoco-eos-node.so"})

  def test_default_candidate_uses_standard_hardware_contracts(self) -> None:
    contract = contributions()
    definitions = {item["id"]: item for item in contract["node_types"]}
    self.assertEqual(set(definitions), {
      "eos.hardware.camera.device@v0.2",
      "eos.hardware.camera.control@v0.2",
      "eos.hardware.base.device@v0.2",
      "eos.hardware.base.normalized_axes@v0.2",
      "eos.hardware.manipulator.device@v0.2",
      "eos.hardware.manipulator.normalized_cartesian@v0.2",
      "eos.hardware.gripper.binary@v0.2",
      "eos.hardware.torso.normalized_axes@v0.2",
    })
    self.assertEqual(contract["processes"], [])
    for definition in definitions.values():
      self.assertEqual(definition["layer"], "hardware")
      for port in definition["inputs"]:
        if definition["kind"] == "camera":
          self.assertEqual(port, {
            "name": "control", "data_type": "camera_control@v0.1", "required": False,
            "description": "Admitted spectator pose updates handled by the EOS camera service owner",
            "transport": "unix_socket", "delivery_mode": "event", "data_class": "event",
            "contract": {"owner": "isos", "id": "camera_control@v0.1", "version": "0.1"},
          })
          continue
        self.assertEqual(port["data_class"], "command")
        self.assertEqual(port["contract"],
                         {"owner": "isos", "id": port["data_type"], "version": "1.0"})
      self.assertEqual([port["name"] for port in definition["outputs"]],
                       ["frame"] if definition["id"] == "eos.hardware.camera.device@v0.2" else
                       [] if definition["kind"] == "camera" else
                       ["observation", "end_effector_pose", "receipt"]
                       if definition["id"] == "eos.hardware.manipulator.device@v0.2" else
                       ["observation", "receipt"])
      if definition["kind"] == "camera":
        self.assertEqual(definition["interaction_roles"],
                         ["publisher"] if definition["outputs"] else ["subscriber"])
        self.assertNotIn("endpoints", definition)
      else:
        self.assertEqual(definition["interaction_roles"], ["publisher", "service"])
        self.assertEqual(definition["endpoints"], [
          {"name": port["name"], "role": "service", "input": port["name"], "output": "receipt"}
          for port in definition["inputs"]
        ])
        receipt = definition["outputs"][-1]
        self.assertEqual((receipt["data_type"], receipt["transport"], receipt["delivery_mode"]),
                         ("command_receipt@v0.2", "none", "declaration"))
    for node_set in contract["node_sets"]:
      for node in node_set["nodes"]:
        profile = node["profile"]
        self.assertEqual(profile["package"]["version"], PACKAGE_VERSION)
        if profile["node_type"] == "eos.hardware.manipulator.device@v0.2":
          self.assertNotIn("max_joint_speed_rad_s", profile["movement"]["limits"])
        if node["group"] == "base":
          self.assertEqual(profile["frame_id"],
                           "base_link" if node_set["id"] == "native" else "world")
        if node["group"] == "manipulator":
          self.assertEqual(profile["frame_id"], "robot_base")


if __name__ == "__main__":
  unittest.main()
