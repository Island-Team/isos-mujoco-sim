#!/usr/bin/env python3
"""Exercise the package checker through the public one-shot exchange."""

import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from nodes import PACKAGE_VERSION  # noqa: E402


def main(binary: Path) -> None:
    def request(config: dict, *services: str) -> dict:
        body = {
            "protocol": "isos.package-check@v1",
            "package": {"id": "island/mujoco-sim", "version": PACKAGE_VERSION},
            "scope": "selection" if services else "draft",
            "services": list(services),
            "config": config,
        }
        checked = subprocess.run(
            [str(binary)], input=json.dumps(body), capture_output=True, text=True,
            timeout=5, check=True,
        )
        assert not checked.stderr, checked.stderr
        return json.loads(checked.stdout)

    assert request({})["status"] == "ok"
    native = {"host": {"mujoco_root": "/valid/mujoco"}}
    assert request(native, "native")["status"] == "ok"
    malformed = {"host": {"mujoco_root": "relative-path"}}
    assert request(malformed, "native")["path"] == "/host/mujoco_root"
    assert request(malformed)["status"] == "error"
    assert request(native, "robocasa")["status"] == "error"
    assert request(native, "unknown")["status"] == "error"
    native["host"].update(robocasa_assets="/valid/assets", python_interpreter="/valid/python")
    assert request(native, "native", "robocasa")["status"] == "ok"
    native["host"]["python_interpreter"] = "/valid/assets"
    assert request(native, "robocasa")["path"] == "/host/python_interpreter"
    assert request(native, "native")["status"] == "ok"


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
