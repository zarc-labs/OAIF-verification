"""Focused Edition 7 structural and trace regression (not semantic conformance)."""
import argparse
import copy
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

CORPORA = {
    "semantic-library": "semantic-library",
    "composition": "composition",
    "timing": "timing",
    "module-set": "module-set",
    "interaction": "interaction",
    "representations": "representations",
    "module-set.extended": "module-set",
    "edition-transition": "edition-transition",
}

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def mutate(document, operation, remove=False):
    pointer = operation if remove else operation["path"]
    if not pointer.startswith("/"):
        raise ValueError(f"Unsupported pointer: {pointer}")
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")]
    node = document
    for part in parts[:-1]:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if isinstance(node, list) and parts[-1] == '-' and not remove:
        node.append(copy.deepcopy(operation['value']))
        return
    key = int(parts[-1]) if isinstance(node, list) else parts[-1]
    if remove:
        del node[key]
    else:
        node[key] = copy.deepcopy(operation["value"])

def check(root):
    folder = root / "edition7"
    manifest = read(folder / "release-candidate.json")
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    if actual != set(manifest["artifacts"]):
        raise AssertionError(f"Artifact inventory mismatch: {actual ^ set(manifest['artifacts'])}")
    schemas = [read(root / "edition6/bundle.schema.json")] + [
        read(folder / (name + ".schema.json")) for name in sorted(set(CORPORA.values()))
    ]
    for schema in schemas:
        Draft202012Validator.check_schema(schema)
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas)
    validators = {
        name: Draft202012Validator(read(folder / (name + ".schema.json")), registry=registry)
        for name in set(CORPORA.values())
    }
    outcomes = []
    for corpus, schema_name in CORPORA.items():
        fixture = read(folder / (corpus + ".example.json"))
        for case in read(folder / (corpus + ".cases.json")):
            item = copy.deepcopy(fixture)
            for op in case.get("set", []):
                mutate(item, op)
            for op in case.get("remove", []):
                mutate(item, op, remove=True)
            actual = validators[schema_name].is_valid(item)
            expected = case["expect"] != "SCHEMA"
            outcomes.append({"id": case["id"], "expectedSchemaValid": expected, "observedSchemaValid": actual})
    all_ids = []
    for name in manifest["artifacts"]:
        if name.endswith((".cases.json", ".values.json", "-cases.json")):
            all_ids.extend(c["id"] for c in read(folder / name))
    if len(all_ids) != len(set(all_ids)):
        raise AssertionError("Duplicate case IDs")
    trace_ids = {c for rule in read(folder / "trace.json") for c in rule["cases"]}
    if trace_ids != set(all_ids):
        raise AssertionError(f"Trace mismatch: {trace_ids ^ set(all_ids)}")
    migration = read(folder / "edition-transition.inventory.json")
    earlier = read(root / "edition6/bundle.schema.json")
    if set(earlier["properties"]) != {x["field"] for x in migration["fieldDisposition"]}:
        raise AssertionError("Edition 6 field inventory mismatch")
    if read(root / "edition6/release.json")["artifacts"] != {x["path"]: x["classification"] for x in migration["artifactDisposition"]}:
        raise AssertionError("Edition 6 artifact disposition mismatch")
    carrier = read(folder / "edition-transition.example.json")
    preserved = []
    for entry in migration["referenceBundles"]:
        original = read(root / entry["path"])
        wrapped = {**carrier, "sourceBundle": original}
        round_trip = json.loads(json.dumps(wrapped))["sourceBundle"]
        valid = validators["edition-transition"].is_valid(wrapped)
        if not valid or round_trip != original:
            raise AssertionError(f"Reference carrier failure: {entry['path']}")
        preserved.append(entry["path"])
    failures = [r for r in outcomes if r["expectedSchemaValid"] != r["observedSchemaValid"]]
    report = {
        "candidate": manifest["candidate"],
        "structuralCases": len(outcomes),
        "structuralMatches": len(outcomes)-len(failures),
        "failures": failures,
        "traceableCases": len(all_ids),
        "preservedReferenceBundles": preserved,
        "scope": "JSON Schema declaration admission, inventory, trace coverage, JSON-value preservation only",
        "semanticConformance": "NOT EVALUATED",
        "independentImplementation": "NOT EVALUATED",
        "releaseAuthorization": "NOT EVALUATED",
    }
    print(json.dumps(report, indent=2))
    return 1 if failures else 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oaif_root", type=Path)
    return check(parser.parse_args().oaif_root)

if __name__ == "__main__":
    raise SystemExit(main())
