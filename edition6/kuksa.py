"""Isolated KUKSA smoke test. Only synthetic vehicle-speed data."""
import grpc
import json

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


sys.path.insert(0,str(Path("generated").resolve()))
from kuksa.val.v1 import val_pb2, val_pb2_grpc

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
broker, cli = image + "@sha256:e7f8e6907e1a4c839998f88af4c1f9f20c8118b2c1e1c09bfd26d569b136f83b", image + "-cli@sha256:8c17957cccc18bdfe0010f757d1a2ebc16ca994d85038463259834e08783e72c"
for tag in (broker, cli):
    run("docker", "pull", tag)
    print(run("docker", "image", "inspect", "--format", "{{.RepoDigests}}", tag))
container = run("docker", "run", "--rm", "-d", "-p", "127.0.0.1::55555", broker, "--insecure").strip()
try:
    args = ["docker", "run", "--rm", "-t", "-e", "TERM=xterm", "--network", "container:" + container, cli,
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
    endpoint = run("docker","port",container,"55555/tcp").strip()
    require(endpoint.startswith("127.0.0.1:"), "LOOPBACK")
    with grpc.insecure_channel(endpoint) as channel:
        stub = val_pb2_grpc.VALStub(channel)
        response = stub.Get(val_pb2.GetRequest(entries=[
            val_pb2.EntryRequest(path=mapping["selector"])]),timeout=10)
        require(not response.errors and not response.HasField("error") and len(response.entries)==1,"RPC")
        row = response.entries[0]
        require(row.path==mapping["selector"] and row.value.float==42.25,"SECOND_READER")
        print(json.dumps({"path":row.path,"value":row.value.float,"unit":leaf["unit"]}))
        Path("evidence/measurement.json").write_text(json.dumps({"path":row.path,"value":row.value.float,"unit":leaf["unit"]}))
finally:
    run("docker", "rm", "-f", container)
