"""OAIF 6 offline verifier. No runtime qualification."""
import copy
import hashlib
from language import validate_language, projection
from decimal import Decimal
import json
import sys
from pathlib import Path

import rfc8785
from jsonschema import Draft202012Validator


def unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("DUPLICATE_KEY")
    return result


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def digest(value):
    return "sha256:" + hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def require(condition, code):
    if not condition:
        raise ValueError(code)


def index(rows, field):
    result = {row[field]: row for row in rows}
    require(len(rows) == len(result), "DUPLICATE_ID")
    return result


def validate(b, schema, catalogue):
    require(schema.is_valid(b), "SCHEMA")
    c = b["contract"]
    identity = digest(c)
    members = index(c["members"], "name")
    nodes = index(b.get("node", []), "id")
    packages = index(b.get("package", []), "id")
    inventory = index(b.get("inventory", []), "node")
    for section in ("mapping", "service", "delivery", "timing", "assurance", "privacy", "model"):
        for row in b.get(section, []):
            require(row["member"] in members, "UNKNOWN_MEMBER")
    for m in members.values():
        require((m["kind"] == "operation") == (m["access"] == "invoke"), "ACCESS")
    validate_language(b,schema,members,nodes)
    selectors=set()
    for r in b.get("mapping", []):
        selector=r['selector']
        if r['target'] in ('CAN','CAN FD','LIN','DBC') and all(x.isascii() and x.isdigit() and len(x)<=10 for x in selector.split(':')):
            selector=':'.join(str(int(x)) for x in selector.split(':'))
        key=(r['target'],r['edition'],selector)
        require(key not in selectors,'COLLISION')
        selectors.add(key)
        m = members[r["member"]]
        require(not set(r["loss"]).intersection(r["mandatory"]), "MANDATORY_LOSS")
        projection(r,m,schema)
        if r["target"] in ("VSS","KUKSA"):
            require(m["kind"] == "property", "KIND")
            leaf = catalogue.get("4.0", {}).get(r["selector"])
            require(leaf is not None, "UNKNOWN_LEAF")
            require(all(leaf[k] == r[k] for k in ("datatype", "meaning", "unit")), "LEAF_MISMATCH")
            require(m["type"] == "float32" and m["access"] == "read", "TYPE")
        require(all(m[k] == r[k] for k in ("unit", "meaning")), "SEMANTIC_DRIFT")
    providers=set()
    for r in b.get("service", []):
        key=(r["member"],r["provider"])
        require(key not in providers, "DUPLICATE_PROVIDER")
        providers.add(key)
        require(r["discovered"] and r["authorized"] and not r["revoked"], "DENIED")
        require(set(r["required"]) <= set(r["supported"]), "CAPABILITY")
    for r in b.get("delivery", []):
        require(members[r["member"]]["kind"] == "stream", "STREAM")
        require(r["state"] == "open" and not r["released"], "INACTIVE")
        require(r["sequence"] >= r["next"] or r["replay"], "REPLAY")
        require(r["sequence"] <= r["next"] or r["gap"] == "report", "GAP")
    for r in b.get("timing", []):
        require(r["stages_ns"] and sum(r["stages_ns"]) + r["uncertainty_ns"] <= r["deadline_ns"], "DEADLINE")
        require(r["age_ns"] + r["uncertainty_ns"] <= r["freshness_ns"], "STALE")
    for r in b.get("deployment", []):
        require(r["node"] in nodes and r["contract"] == identity, "PLACEMENT")
    for name, node in nodes.items():
        for key in ("cpu", "memory", "bandwidth"):
            require(sum(r[key] for r in b.get("deployment", []) if r["node"] == name) <= node[key], "CAPACITY")
    for name, inv in inventory.items():
        require(name in nodes and set(inv["installed"]) <= packages.keys(), "INVENTORY")
        require(len(inv['installed'])==len(set(inv['installed'])), 'DUPLICATE_INSTALL')
    pending = set(packages)
    while pending:
        ready = {k for k in pending if set(packages[k]["dependencies"]) <= packages.keys() - pending}
        require(ready, "DEPENDENCY")
        pending -= ready
    for name,inv in inventory.items():
        installed=set(inv['installed'])
        require(all(set(packages[k]['dependencies'])<=installed for k in installed),'INITIAL_DEP')
        require(all(packages[k]['hardware']==nodes[name]['platform'] for k in installed),'INITIAL_PLATFORM')
    for u in b.get("update", []):
        installed = set(inventory.get(u["node"], {}).get("installed", []))
        require(u["from"] in installed and u["to"] in packages and u["to"] not in installed, "UPDATE")
        target = packages[u["to"]]
        require(target["hardware"] == nodes[u["node"]]["platform"] and target["contract"] == identity, "TARGET")
        retained = installed - {u["from"]}
        require(installed <= set(u["compatible"]), "MIXED_VERSION")
        require(all(set(packages[k]["dependencies"]) <= retained | {u["to"]} for k in retained | {u["to"]}), "MISSING_DEP")
        require(u["consent"] and u["healthy"], "HOLD")
    for r in b.get("privacy", []):
        require(not r["export"] or r["consent"], "EXPORT")
    for r in b.get("model", []):
        require(r["shape"] and r["confidence_ppm"] <= 1000000 and r["threshold_ppm"] <= 1000000, "MODEL")
        require(r["confidence_ppm"] >= r["threshold_ppm"], "FALLBACK")
    for r in b.get("registry", []):
        require(c["id"].startswith(r["namespace"] + ".") and r["contract"] == identity, "REGISTRY")
    return digest(b)


def compare(old, new):
    a, b = old["contract"], new["contract"]
    require(a["id"] == b["id"], "IDENTITY")
    if a.get("types",[]) != b.get("types",[]):
        return "BREAKING"
    after = index(b["members"], "name")
    return "BREAKING" if any(after.get(m["name"]) != m for m in a["members"]) else "COMPATIBLE"


def main(args):
    command, folder, *paths = args
    root = Path(folder)
    spec = read(root / "bundle.schema.json")
    Draft202012Validator.check_schema(spec)
    schema = Draft202012Validator(spec)
    catalogue = read(root / "example-leaves.json")
    def check(b):
        return validate(b, schema, catalogue)
    if command == "test":
        cases = read(root / "cases.json")
        index(cases, "id")
        observations=[]
        for case in cases:
            b = read(root / case["example"])
            for path, value in case["set"].items():
                keys = path.split("/")
                obj = b
                for key in keys[:-1]:
                    obj = obj[int(key) if isinstance(obj, list) else key]
                obj[keys[-1]] = value
            try:
                check(b)
                outcome = "PASS"
            except ValueError as exc:
                outcome = str(exc)
            observations.append(dict(id=case["id"],expected=case["expect"],observed=outcome))
            require(outcome == case["expect"], f'{case["id"]}: got {outcome}')
        if paths:
            require(len(paths)==1,'ARGUMENTS')
            Path(paths[0]).write_text(json.dumps(observations,indent=2)+'\n',encoding='utf-8')
        minimal = read(root / "speed.json")
        changed = copy.deepcopy(minimal)
        changed["contract"]["members"][0]["meaning"] = "wheel-speed"
        require(compare(minimal, changed) == "BREAKING" and compare(minimal, minimal) == "COMPATIBLE", "DIFF")
        print(len(cases), "vectors and two comparison checks passed")
    elif command in ("validate", "diff"):
        docs = [read(p) for p in paths]
        require(len(docs) == (2 if command == "diff" else 1), "ARGUMENTS")
        hashes = [check(b) for b in docs]
        print(compare(*docs) if command == "diff" else hashes[0])
    else:
        raise SystemExit("use test, validate or diff")


if __name__ == "__main__":
    main(sys.argv[1:])
