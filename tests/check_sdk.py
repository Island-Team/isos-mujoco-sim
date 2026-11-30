#!/usr/bin/env python3
"""Reject wrapper declaration and ABI drift against an explicit SDK checkout."""

import argparse
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_sdk


class CompatibilityTests(unittest.TestCase):
    def test_current_declarations_match(self):
        self.assertEqual(check_sdk.check_declarations(self.isos_root), 7)

    def test_missing_node_identity_rejects(self):
        value = deepcopy(check_sdk.contributions())
        value["node_types"][0].pop("id")
        with patch.object(check_sdk, "contributions", return_value=value):
            with self.assertRaises(jsonschema.ValidationError):
                check_sdk.check_declarations(self.isos_root)

    def test_header_drift_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "include").mkdir()
            (root / "include/isos_node_v2.h").write_text("incompatible ABI")
            with patch.object(check_sdk, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "hardware ABI differs"):
                    check_sdk.check_declarations(self.isos_root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isos-root", type=Path, required=True)
    args, remaining = parser.parse_known_args()
    CompatibilityTests.isos_root = args.isos_root.resolve(strict=True)
    unittest.main(argv=[sys.argv[0], *remaining])
