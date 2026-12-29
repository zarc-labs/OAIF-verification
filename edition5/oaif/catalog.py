"""Declarative wire-binding catalog checks."""
from .contract import data_path, digest, fail, load, structural, validate
from .profile_registry import ALL_PROFILES, PROFILE_GROUPS, PROFILE_VERSION, WIRE_PROFILES

NOT_ASSESSED_BY_REFERENCE_TOOL = "NOT_ASSESSED_BY_REFERENCE_TOOL"
# The other state `schemas/binding-catalog.schema.json` admits for a row's own qualification
# record. Named here because `summary` counts it rather than assuming no row carries it, and
# bound to the schema enum by `tests/test_wire_encoding.py` so the two cannot drift apart.
QUALIFIED_BY_DECISION_RECORD = "QUALIFIED_BY_DECISION_RECORD"


def entries() -> list[dict]:
    catalog = load(data_path("bindings/catalog.json"))
    structural(catalog, "binding-catalog.schema.json")
    rows = catalog["entries"]
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        fail("catalog", "duplicate technology ID")
    executable = [row for row in rows if row["state"] == "EXECUTABLE_SLICE"]
    if {row["profile"] for row in executable} != set(ALL_PROFILES):
        fail("catalog", "wire profile registry mismatch")
    if any(row["profile_version"] != PROFILE_VERSION or row["exercise_kind"] != "WIRE"
           for row in executable):
        fail("catalog", "wire profile version or exercise category mismatch")
    if any(row["state"] != "EXECUTABLE_SLICE" for row in rows):
        fail("catalog", "only shipped declarative wire mappings may appear in this catalog")
    return rows


def summary(include_remaining: bool = False) -> dict:
    rows = entries()
    # Every count below is measured off the register it reports on, so the census moves with the
    # data instead of being re-declared beside it. The published values are unchanged for the
    # shipped catalog: one EXECUTABLE_SLICE row per wire profile, no model or native slice in the
    # registry leaf, and no row qualified by a decision record. `completion` stays a stated policy
    # rather than a count -- this slice ships declarative mappings only, so `--require-complete` on
    # the CLI is a refusal by design, which `tests/test_wire_encoding.py` pins.
    qualified = [row for row in rows if row["qualification_state"] == QUALIFIED_BY_DECISION_RECORD]
    result = {
        "catalog_entries": len(rows),
        "executable_slices": len([row for row in rows if row["state"] == "EXECUTABLE_SLICE"]),
        "wire_slices": len(WIRE_PROFILES),
        "model_slices": len(PROFILE_GROUPS.get("MODEL", ())),
        "native_slices": len(PROFILE_GROUPS.get("NATIVE", ())),
        "planned_not_tested": len([row for row in rows if row["state"] == "PLANNED_NOT_TESTED"]),
        "fully_qualified": len(qualified),
        "completion": "DECLARATIVE_ONLY",
        "qualification": (NOT_ASSESSED_BY_REFERENCE_TOOL
                          if len(qualified) != len(rows) else "FULLY_QUALIFIED_REGISTER"),
        "external_qualification": "NOT_CLAIMED",
    }
    if include_remaining:
        # Read off the register rather than restated as a constant. `entries()` refuses every row
        # whose state is not EXECUTABLE_SLICE, so this partition is empty for the published
        # catalog today; a literal `[]` would have kept reporting "nothing remains" after that
        # guard moved, and `tests/test_wire_encoding.py` refuses a register that gets a row past
        # it without the backlog naming it.
        result["remaining"] = [row for row in rows if row["state"] != "EXECUTABLE_SLICE"]
    return result
