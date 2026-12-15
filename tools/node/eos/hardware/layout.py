"""Common package declarations for shared EOS hardware node types."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Port:
  name: str
  datatype: str
  data_class: str

  def definition(self) -> dict:
    command = self.data_class == "command"
    version = "1.0" if command else ("0.1" if self.datatype == "joint_channels@v0.1" else "0.2")
    return {"name": self.name, "data_type": self.datatype, "required": False,
            "description": f"MuJoCo {self.name} {self.data_class}", "transport": "in_process",
            "delivery_mode": "event", "data_class": self.data_class,
            "contract": {"owner": "isos" if command else "eos",
                         "id": self.datatype, "version": version}}


@dataclass(frozen=True)
class HardwareType:
  id: str
  group: str
  capabilities: tuple[str, ...]
  safety_adapter: str | None
  inputs: tuple[Port, ...]
  outputs: tuple[Port, ...]

  def definition(self) -> dict:
    inputs = [port.definition() for port in self.inputs]
    outputs = [port.definition() for port in self.outputs]
    safety = self.safety_adapter
    definition = {"id": self.id, "core": "eos", "layer": "hardware", "group": self.group,
                  "kind": self.group, "lifecycle": "adapter", "capabilities": list(self.capabilities),
                  "description": f"MuJoCo {self.group} device adapter", "settings": [],
                  "inputs": inputs, "outputs": outputs,
                  "implementation": {"kind": "native_plugin", "abi": "isos_node_v2",
                                     "library": "lib/libmujoco-eos-node.so"}}
    definition["interaction_roles"] = ["publisher", "service" if safety else "subscriber"]
    if safety is not None:
      definition["endpoints"] = [
        {"name": port["name"], "role": "service", "input": port["name"], "output": "receipt"}
        for port in inputs
      ]
      outputs.append({"name": "receipt", "data_type": "command_receipt@v0.2",
                      "required": False, "transport": "none", "delivery_mode": "declaration",
                      "data_class": "event",
                      "description": "Correlated EOS Dispatcher reply to the admitted command"})
    if safety is not None:
      definition["safety_adapter_type"] = safety
    return definition
