"""Edition 5 declaration checks and detached release evidence."""
import hashlib
import json
from pathlib import Path
from oaif.contract import InvalidContract, validate
from oaif.semantics import declaration_diff, evolution_class


def require(condition, label):
    if not condition:
        raise ValueError(label)


def check_evolution(cases):
    seen = set()
    outcomes = set()
    for case in cases:
        key = case["id"]
        require(key not in seen and case["clause"] == "OAIF2-084", key)
        seen.add(key)
        old, new = case["before"], case["after"]
        validate(old)
        validate(new)
        try:
            changes = declaration_diff(old, new)
        except InvalidContract:
            require(old["id"] != new["id"], key)
            changes, outcome = [], "REFUSE"
        else:
            outcome = evolution_class(changes)
        require(changes == case["changes"] and outcome == case["result"], key)
        outcomes.add(outcome)
        if "member_removed" in changes and "member_added" in changes:
            require(outcome == "SUBTRACTIVE", key)
            outcomes.add("MIXED")
    require(outcomes == {"IDENTICAL", "VERSION_ONLY", "ADDITIVE", "SUBTRACTIVE",
                         "MUTATIVE", "REFUSE", "MIXED"}, "evolution coverage")
    print(f"Verified {len(seen)} evolution cases")


SPANS = {"CAN FD": ("start_bit", "bit_width", "payload_bytes"),
         "LIN": ("signal_offset", "signal_width", "payload_bytes"),
         "DBC": ("start_bit", "width", "frame_bytes"),
         "FIBEX": ("bit_position", "signal_width", "pdu_bytes")}


def consistent(target, data):
    if target in SPANS:
        offset, width, size = SPANS[target]
        return data[offset] + data[width] <= 8 * data[size]
    if target == "Automotive Ethernet":
        return data["payload_bytes"] <= data["mtu_bytes"]
    if target == "DDS":
        return data["history_depth"] <= data["samples_per_instance"]
    if target == "UDS":
        return data["session"] in data["permitted_sessions"]
    return True


def check_decisions(directory, revision, verifier, manual):
    """Check record consistency. Human authority is assessed in the evidence review."""
    directory = Path(directory)
    with (directory / "decisions.json").open(encoding="utf-8") as stream:
        doc = json.load(stream)
    require(doc["revision"] == revision and doc["verifier"] == verifier
            and doc["version"] == "5.0.0", "decision target mismatch")
    records = doc["decisions"]
    require(set(records) == {"WP08", "WP09", "WP11"} | set(manual), "decision coverage")
    for key, row in records.items():
        require(row["revision"] == revision and row["result"] == "APPROVED", key)
        require(all(isinstance(row[k], str) and row[k].strip() for k in
                    ("actor", "role", "rationale", "sha256")), key)
        require(row["role"] == (manual[key] if key in manual else
                {"WP08":"independent_specification_reviewer","WP09":"rights_owner",
                 "WP11":"project_owner"}[key]), key)
        evidence = directory / (key + ".md")
        require(evidence.is_file() and not evidence.is_symlink(), key)
        data = evidence.read_bytes()
        require(revision.encode() in data and hashlib.sha256(data).hexdigest() == row["sha256"], key)
    require(records["WP08"]["actor"].strip().casefold() != records["WP11"]["actor"].strip().casefold(),
            "independent reviewer and owner must be distinct")
    return {"revision": revision, "verifier": verifier, "status": "EVIDENCE_RECORDS_VALID",
            "decisions": sorted(records), "publication_authorized_by_automation": False}


def enforcement(rows, trace):
    levels = {"STRUCTURAL", "SEMANTIC", "MANUAL", "EXTERNAL", "OUT_OF_SCOPE"}
    require(set(rows) == {r["id"] for r in trace}, "enforcement coverage")
    for r in trace:
        level = rows[r["id"]]
        require(level in levels, r["id"])
        if r["review"] in ("external", "manual"):
            require(level == r["review"].upper(), r["id"])
