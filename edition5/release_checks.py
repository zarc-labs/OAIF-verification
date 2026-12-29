"""Edition 5 declaration checks and detached release evidence."""
import hashlib
import json
from pathlib import Path

# The four oracle names are bound lazily by `_load_oracle()` rather than imported at module scope:
# `oaif/contract.py:626` reads the profile registry while it is being imported, so a module-level import made
# every check in this file unimportable outside a full specification tree (issue #14). They are not pre-declared
# as `None` sentinels either -- that keeps the import cheap but puts the names in this module's namespace, which
# is the exact regression `tests/test_decision_verifier.py:141` refuses. A module `__getattr__` (PEP 562) serves
# readers outside this file instead, and the binding goes into `globals()` because a function body resolves
# global names without consulting it, and because `tests/test_release_evidence.py:74` both reads the real
# `evolution_class` and patches it: an import bound to a function-local name made that patch inert, which is the
# defect this replaces.
_ORACLE = {"InvalidContract": ("oaif.contract", "InvalidContract"),
           "validate": ("oaif.contract", "validate"),
           "declaration_diff": ("oaif.semantics", "declaration_diff"),
           "evolution_class": ("oaif.semantics", "evolution_class")}


def _load_oracle():
    """Bind each absent oracle name, leaving any replacement a test installed in place.

    Membership, not a sentinel value, is the test: a name already in the namespace may be a stub or a spy that
    a caller installed deliberately, and overwriting it would make the substitution unobservable.
    """
    from importlib import import_module
    for name, (module, attr) in _ORACLE.items():
        if name not in globals():
            globals()[name] = getattr(import_module(module), attr)


def __getattr__(name):
    # Only attribute access on the module reaches here; in-module global lookups do not, which is why
    # `check_evolution` calls `_load_oracle()` itself. Resolving a name loads the whole set so a later bare
    # lookup in any check cannot find one bound oracle and one still missing.
    if name in _ORACLE:
        _load_oracle()
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def require(condition, label):
    if not condition:
        raise ValueError(label)


# The only evolution labels this checker can witness. Five come from `evolution_class` and the
# sixth (`REFUSE`) is the state `declaration_diff` reaches before a class is computed, because two
# declarations that disagree on `id` cannot be diffed at all. "MIXED" is absent on purpose: a
# change-set that both adds and removes a member is decided by precedence, not by a seventh state,
# and neither `oaif/semantics.py` nor the 5.0.0 specification's schemas name such a label.
EVOLUTION_CLASSES = ("IDENTICAL", "VERSION_ONLY", "ADDITIVE", "SUBTRACTIVE", "MUTATIVE", "REFUSE")


def check_evolution(cases):
    # `_load_oracle()` binds the oracle names into this module's globals on first call, so importing this file
    # never requires a full specification tree (issue #14) while the names below still resolve through the module
    # namespace -- which is what lets a test patch `release_checks.evolution_class` and observe the calls. The
    # refusal vocabulary is unchanged: `InvalidContract` still bounds an un-diffable pair, and no caller of this
    # function passes or receives anything different.
    _load_oracle()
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
    # Coverage is measured against the labels the corpus actually produced. The previous version
    # manufactured the missing seventh label from the same add-and-remove case it had just
    # classified, so the set comparison below could only ever be satisfied by an injection; no
    # input, correct or not, could have failed it for want of that label.
    require(outcomes == set(EVOLUTION_CLASSES), "evolution coverage")
    print(f"Verified {len(seen)} evolution cases")
    # Reported so a caller can check that every claimed label was produced by the oracle rather
    # than by the gate itself. `review.py` runs the check for its refusal alone and ignores this.
    return {"cases": len(seen), "outcomes": sorted(outcomes)}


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
    # The remaining registered targets carry no cross-field rule here because their metadata schema
    # already states every bound they claim; `tests/test_release_evidence.py` pins that exactly the
    # targets with an "*-inconsistent" conformance case are the ones this function answers for.
    return True


def check_decisions(directory, revision, verifier, manual, expected_version="5.0.0"):
    """Check record consistency. Human authority is assessed in the evidence review.

    `expected_version` is the edition the record set declares. The default is the exact literal this gate
    hard-coded before issue #14, so every existing caller -- including the only live one, `review.py` -- keeps
    the verdict it returns today, and a record set from another edition is still refused as a target mismatch.
    A caller that has genuinely moved eras names the version it means; nothing defaults forward, and no value
    of this parameter grants anything. The refusal limbs, the required record set and the returned fields are
    unchanged, and the `publication_authorized_by_automation` field stays a hard `False` on the pass path.
    """
    directory = Path(directory)
    with (directory / "decisions.json").open(encoding="utf-8") as stream:
        doc = json.load(stream)
    require(doc["revision"] == revision and doc["verifier"] == verifier
            and doc["version"] == expected_version, "decision target mismatch")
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
