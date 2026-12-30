"""Execute the per-work-package release-approval record gate and record its verdict.

This module is a thin, auditable driver for `release_checks.check_decisions`, the estate's only
per-work-package release-approval record verifier. Before issue #14 the function was reachable in
production only from `review.py:228`, behind `REVIEW_MODE=final`, and no CI step ever executed that
path or collected its output, so the gate's real-world behaviour was unobserved.

Design rules enforced here, in order of importance:

* The gate is executed against the evidence directory that is actually retained in this repository.
  If that directory carries no `decisions.json` -- which is the measured situation for
  `release-evidence/5.0.0/<revision>/` -- the honest recorded outcome is a REFUSAL, not a pass.
* Nothing here grants authority. `check_decisions` returns
  `publication_authorized_by_automation: false` on every path and this driver re-asserts that.
* `--expect` is mandatory: an unanticipated acceptance and an unanticipated refusal are both red.
* A refusal is reported with the exception type and message that produced it, so a reader can see
  which limb fired rather than being told a number of checks "passed".

Usage:
    python -B edition5/decision_gate.py --evidence <dir> --revision <sha> \
        --verifier <sha> [--manual-owners <traceability.json>] --expect refuse|accept \
        --out <decision-check.json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from release_checks import check_decisions  # noqa: E402

SCHEMA = "zarc.oaif.release-approval-gate/1"
LIMITATIONS = (
    "Synthetic-capable record verifier run against retained evidence on this host. It is not an "
    "independent review, not a qualification, and not an authorisation to publish; the human "
    "authority it checks is assessed in the evidence review, outside this repository."
)


def manual_owners(path: Path | None) -> dict[str, str]:
    """Derive the manual-review owner map exactly as `edition5/review.py:227` does."""
    if path is None:
        return {}
    rows = json.loads(Path(path).read_text(encoding="utf-8"))["obligations"]
    return {row["id"]: row["disposition"]["owner"] for row in rows if row["review"] == "manual"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--evidence", required=True, type=Path,
                        help="directory holding decisions.json and WPnn.md records")
    parser.add_argument("--revision", required=True, help="40-hex specification revision the records bind to")
    parser.add_argument("--verifier", help="40-hex verifier revision (default: this checkout's HEAD)")
    parser.add_argument("--manual-owners", type=Path,
                        help="specification governance/requirements-traceability.json for manual rows")
    parser.add_argument("--expected-version", default="5.0.0",
                        help="edition the record set declares; never defaults forward (see release_checks.py)")
    parser.add_argument("--expect", required=True, choices=("accept", "refuse"),
                        help="the only outcome this run may report without turning red")
    parser.add_argument("--out", type=Path, required=True, help="where to write the machine-readable verdict")
    parser.add_argument("--campaign", default=os.environ.get("GENESIS_CAMPAIGN", "unspecified-campaign"))
    args = parser.parse_args()

    verifier = args.verifier or subprocess.check_output(
        ["git", "-C", str(HERE.parent), "rev-parse", "HEAD"], text=True).strip()
    records = manual_owners(args.manual_owners)
    evidence_exists = (args.evidence / "decisions.json").is_file()

    record: dict[str, object] = {
        "schema": SCHEMA,
        "campaign": args.campaign,
        "gate": "check_decisions",
        "gate_source": "edition5/release_checks.py:116",
        "live_call_site": "edition5/review.py:228 (REVIEW_MODE=final only)",
        "evidence_directory": str(args.evidence).replace(os.sep, "/"),
        "evidence_files": sorted(p.name for p in args.evidence.iterdir() if p.is_file())
                          if args.evidence.is_dir() else None,
        "decision_records_present": evidence_exists,
        "bound_revision": args.revision,
        "bound_verifier": verifier,
        "expected_version": args.expected_version,
        "manual_owner_rows_supplied": len(records),
        "independent_reviewer_identity_recorded": False,
        "not_established": [
            "independent_review", "rights_clearance", "owner_authorisation",
            "hardware_or_runtime_qualification", "production_readiness",
        ],
        "limitation": LIMITATIONS,
    }

    try:
        result = check_decisions(args.evidence, args.revision, verifier, records,
                                 expected_version=args.expected_version)
    except (FileNotFoundError, KeyError, ValueError) as error:
        record.update(verdict="REFUSED", refusal_class=type(error).__name__,
                      refusal_detail=str(error), decision_check=None,
                      publication_authorized_by_automation=False)
    else:
        record.update(verdict="ACCEPTED", decision_check=result,
                      publication_authorized_by_automation=result["publication_authorized_by_automation"])

    authorised = record["verdict"] == "ACCEPTED"
    if authorised and record["publication_authorized_by_automation"] is not False:
        raise SystemExit("check_decisions returned a truthy automation-authorisation field")
    expected = "ACCEPTED" if args.expect == "accept" else "REFUSED"
    record["expectation"] = f"verdict == {expected}"
    record["expectation_met"] = record["verdict"] == expected
    record["artifact_sha256_of_verified_evidence"] = (
        {name: hashlib.sha256((args.evidence / name).read_bytes()).hexdigest()
         for name in record["evidence_files"] or []} if args.evidence.is_dir() else {})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = (f"release-approval gate: verdict={record['verdict']} "
               f"expected={expected} authority=False "
               f"decision_records_present={evidence_exists}")
    if record["verdict"] == "REFUSED":
        summary += f" reason={record['refusal_class']}:{record['refusal_detail'][:120]}"
    print(summary)
    if not record["expectation_met"]:
        print(f"UNEXPECTED GATE OUTCOME: expected {expected}, got {record['verdict']}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
