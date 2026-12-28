"""Isolated KUKSA smoke test. Only synthetic vehicle-speed data."""
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

from check import read, require, validate


def run(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=100)


root = Path(sys.argv[1])
spec = Path(sys.argv[2]) / "spec"
bundle = read(root / "vehicle.json")
catalogue = read(root / "example-leaves.json")
validate(bundle, Draft202012Validator(read(root / "bundle.schema.json")), catalogue)
mapping = bundle["mapping"][0]
require(mapping["selector"] == "Vehicle.Speed", "LEAF")
require("#include Vehicle/Vehicle.vspec Vehicle" in (spec / "VehicleSignalSpecification.vspec").read_text().splitlines(), "ROOT")
leaf = yaml.safe_load((spec / "Vehicle/Vehicle.vspec").read_text())["Speed"]
require(leaf["type"] == "sensor" and all(leaf[k] == mapping[k] for k in ("datatype", "unit")), "SOURCE")
image = "ghcr.io/eclipse-kuksa/kuksa-databroker"
broker, cli = image + ":0.6.0", image + "-cli:0.6.0"
for tag in (broker, cli):
    run("docker", "pull", tag)
    print(run("docker", "image", "inspect", "--format", "{{.RepoDigests}}", tag))
container = run("docker", "run", "--rm", "-d", "--network", "none", broker, "--insecure").strip()
try:
    args = ["docker", "run", "--rm", "--network", "container:" + container, cli,
            "--protocol", "kuksa.val.v1"]
    for attempt in range(10):
        try:
            result = run(*args, "publish", mapping["selector"], "42.25")
            if "OK" in result:
                break
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("publish failed")
    observed = run(*args, "get", mapping["selector"])
    print(observed)
    require(re.search(r"(?<![0-9.])42\.250*(?![0-9.])", observed), "READBACK")
finally:
    run("docker", "rm", "-f", container)
