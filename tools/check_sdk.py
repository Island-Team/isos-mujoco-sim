#!/usr/bin/env python3
"""Check this wrapper against an explicitly selected IsOS SDK checkout.

Run with the selected checkout's prepared Python environment. This is local
compatibility evidence; it does not install, Apply, or qualify a release.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import jsonschema

from nodes import contributions

ROOT = Path(__file__).resolve().parents[1]


def check_declarations(isos_root: Path) -> int:
    """Validate contributed declarations and the exact public hardware ABI."""
    schema_path = isos_root / "contract/foundation/schemas/graph/node-type.v2.schema.json"
    schema = json.loads(schema_path.read_text())
    validator = jsonschema.validators.validator_for(schema)(schema)
    declarations = contributions()["node_types"]
    for definition in declarations:
        validator.validate(definition)
    expected = (isos_root / "contract/node/isos_node.h").read_bytes()
    if (ROOT / "include/isos_node_v2.h").read_bytes() != expected:
        raise ValueError("vendored hardware ABI differs from selected SDK; review before building")
    for name in ("isos_package_check.hpp", "isos_node_json.hpp"):
        reference = isos_root / "crates/eos-node-interface/include" / name
        if (ROOT / "include" / name).read_bytes() != reference.read_bytes():
            raise ValueError(f"vendored checker header differs from selected SDK: {name}")
    return len(declarations)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isos-root", required=True, type=Path)
    parser.add_argument("--eos-profile", required=True, type=Path)
    parser.add_argument("--plugin", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    isos_root = args.isos_root.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    count = check_declarations(isos_root)
    command = [sys.executable, str(ROOT / "tests/eos_contracts.py"),
               "--eos-profile", str(args.eos_profile.resolve(strict=True)),
               "--plugin", str(args.plugin.resolve(strict=True)), "--output", str(output / "eos")]
    subprocess.run(command, check=True, timeout=180)
    # Import only the public authoring facade from the explicitly selected SDK.
    sys.path.insert(0, str(isos_root))
    from ei.lib.node import DataTypeRegistry

    catalog = json.loads((output / "eos/catalog.json").read_text())
    canonical = catalog["data_types"]
    used = {port["data_type"] for node in contributions()["node_types"]
            for direction in ("inputs", "outputs") for port in node[direction]}
    by_id = {item["id"]: item for item in canonical}
    references = [by_id[identifier] for identifier in sorted(used)]
    registry = DataTypeRegistry(canonical=canonical, references=references)
    for descriptor in references:
        if registry[descriptor["id"]] != descriptor:
            raise ValueError(f"EI descriptor differs: {descriptor['id']}")
    summary = {"node_types": count, "shared_payloads": len(references),
               "hardware_abi": "isos_node_v2", "isos_root": str(isos_root),
               "scope": "declarations, hardware ABI, EOS owner admission, EI descriptor compatibility",
               "limits": "Does not prove managed runtime, EI routes, or release qualification."}
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
