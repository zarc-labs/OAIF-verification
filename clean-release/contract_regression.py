"""OAIF clean-release structural, encoding and traceability checks.

This does not establish semantic admission, independent implementation, or approval.
"""
import argparse
import copy
import json
from decimal import Decimal
from pathlib import Path
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

CORPORA = {
    "semantic-library": "semantic-library",
    "composition": "composition",
    "timing": "timing",
    "interaction": "interaction",
    "representations": "representations",
    "module-set": "module-set",
    "module-set.extended": "module-set",
}

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate name")
        result[key] = value
    return result

def nonfinite(token):
    raise ValueError("nonfinite token")

def scalar_sequences(value):
    if isinstance(value, str):
        value.encode("utf-8", errors="strict")
    elif isinstance(value, dict):
        for k, v in value.items():
            scalar_sequences(k)
            scalar_sequences(v)
    elif isinstance(value, list):
        for item in value:
            scalar_sequences(item)

def parse_text(text):
    try:
        # Encode/decode the supplied text explicitly, including the BOM control.
        text.encode("utf-8", errors="strict")
        if text.startswith("\ufeff"):
            raise ValueError("BOM")
        value = json.loads(text, object_pairs_hook=unique_pairs,
                           parse_constant=nonfinite, parse_float=Decimal)
        if not isinstance(value, dict):
            raise ValueError("object required")
        scalar_sequences(value)
        return "PARSE_ADMIT"
    except (ValueError, UnicodeError):
        return "PARSE_REFUSE"

def mutate(doc, operation, remove=False):
    pointer = operation if remove else operation["path"]
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")]
    node = doc
    for part in parts[:-1]:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if isinstance(node, list) and parts[-1] == "-" and not remove:
        node.append(copy.deepcopy(operation["value"]))
        return
    key = int(parts[-1]) if isinstance(node, list) else parts[-1]
    if remove:
        del node[key]
    else:
        node[key] = copy.deepcopy(operation["value"])

def check(root):
    folder = root / "contract"
    manifest = read(root / "release.json")
    version = (root / manifest["versionSource"]).read_text(encoding="utf-8").strip()
    if not version or manifest["versionSource"] != "VERSION":
        raise AssertionError("Invalid release identity source")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*")
              if p.is_file() and ".git" not in p.relative_to(root).parts}
    if actual != set(manifest["artifacts"]):
        raise AssertionError(f"Inventory mismatch: {actual ^ set(manifest['artifacts'])}")
    for path in actual - {"VERSION"}:
        if version in (root / path).read_text(encoding="utf-8"):
            raise AssertionError(f"Duplicate product release identity in {path}")
    docs = {name: read(folder / (name + ".schema.json")) for name in set(CORPORA.values())}
    for schema in docs.values():
        Draft202012Validator.check_schema(schema)
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs.values())
    validators = {name: Draft202012Validator(schema, registry=registry) for name, schema in docs.items()}
    statuses = []
    for corpus, schema_name in CORPORA.items():
        fixture = read(folder / (corpus + ".example.json"))
        for case in read(folder / (corpus + ".cases.json")):
            item = copy.deepcopy(fixture)
            for op in case.get("set", []):
                mutate(item, op)
            for op in case.get("remove", []):
                mutate(item, op, True)
            statuses.append((case["id"], case["expect"] != "SCHEMA", validators[schema_name].is_valid(item)))
    encoding = read(folder / "encoding.cases.json")
    enc_status = [(c["id"], c["expect"], parse_text(c["text"])) for c in encoding]
    all_ids = [case["id"] for name in manifest["artifacts"]
               if name.endswith((".cases.json", ".values.json"))
               for case in read(root / name)]
    trace = read(folder / "trace.json")
    if len(all_ids) != len(set(all_ids)):
        raise AssertionError("Duplicate case IDs")
    if set(all_ids) != {case for row in trace for case in row["cases"]}:
        raise AssertionError("Trace coverage mismatch")
    failures = [identifier for identifier, expected, actual in statuses+enc_status if expected != actual]
    report = {"productVersion": version, "inventoryFiles": len(manifest["artifacts"]),
              "structuralCases": len(statuses), "structuralMatches": sum(e == a for _, e, a in statuses),
              "encodingCases": len(enc_status), "encodingMatches": sum(e == a for _, e, a in enc_status),
              "traceableCases": len(all_ids), "rules": len(trace), "failures": failures,
              "semanticConformance": "NOT EVALUATED", "independentImplementation": "NOT EVALUATED",
              "consumerAcceptance": "NOT EVALUATED", "releaseAuthorization": "NOT EVALUATED"}
    print(json.dumps(report, indent=2))
    return int(bool(failures))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    raise SystemExit(check(parser.parse_args().root))
