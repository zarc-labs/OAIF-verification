import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import release_checks
from oaif.semantics import evolution_class
from release_checks import (check_decisions, check_evolution, consistent, enforcement,
                           EVOLUTION_CLASSES, SPANS)


class ReleaseChecks(unittest.TestCase):
    def test_exact_capacity(self):
        for target, (start, width, size) in SPANS.items():
            data = {start: 4, width: 12, size: 2}
            self.assertTrue(consistent(target, data))
            data[width] += 1
            self.assertFalse(consistent(target, data))

    def test_evolution_oracle(self):
        cases = json.loads(Path("conformance/evolution-cases.json").read_text())
        cases[0]["result"] = "INVALID"
        self.assertRaises(ValueError, check_evolution, cases)

    def test_detached_evidence(self):
        revision = "a"*40
        verifier = "b"*40
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            data = ("Synthetic fixture " + revision).encode()
            manual = {"OAIF2-024": "test_reviewer"}
            roles = dict(manual, WP08="independent_specification_reviewer",
                         WP09="rights_owner", WP11="project_owner")
            rows = {}
            for key, role in roles.items():
                (directory / (key+".md")).write_bytes(data)
                rows[key] = dict(actor="fixture-"+key, revision=revision, role=role,
                                 rationale="test", result="APPROVED", sha256=hashlib.sha256(data).hexdigest())
            def save():
                (directory/"decisions.json").write_text(json.dumps(dict(
                    version="5.0.0", revision=revision, verifier=verifier, decisions=rows)))
            save()
            args = (directory, revision, verifier, manual)
            self.assertFalse(check_decisions(*args)["publication_authorized_by_automation"])
            self.assertRaises(ValueError, check_decisions, directory, "c"*40, verifier, manual)
            rows["WP08"]["actor"] = rows["WP11"]["actor"]
            save()
            self.assertRaises(ValueError, check_decisions, *args)
            rows["WP08"]["actor"] = "fixture-independent"
            save()
            (directory/"WP09.md").write_bytes(b"edited")
            self.assertRaises(ValueError, check_decisions, *args)
            del rows["WP09"]
            save()
            self.assertRaises(ValueError, check_decisions, *args)

    # ------------------------------------------------------------------ evolution coverage

    def evolution_cases(self):
        # Re-read per test: `check_evolution` is given lists these tests mutate, and a shared
        # module-level list would let one test's corruption decide another's result.
        return json.loads(Path("conformance/evolution-cases.json").read_text())

    def test_re_every_witnessed_label_was_produced_by_the_oracle(self):
        """The coverage gate may only claim labels `evolution_class` or a genuine refusal yielded.

        `check_evolution` used to satisfy its own seventh requirement by adding a label no case
        declares and no oracle can return, so this assertion is the one that gate could never fail.
        """
        cases = self.evolution_cases()
        produced = []
        real = release_checks.evolution_class

        def spy(changes):
            label = real(changes)
            produced.append(label)
            return label

        with patch.object(release_checks, "evolution_class", spy):
            report = check_evolution(cases)
        self.assertIsInstance(report, dict, "the coverage gate reported no label it actually verified")
        self.assertEqual(set(report["outcomes"]), {case["result"] for case in cases})
        self.assertEqual(set(report["outcomes"]) - {"REFUSE"}, set(produced))
        self.assertNotIn("MIXED", report["outcomes"])
        self.assertEqual(report["cases"], len(cases))

    def test_re_add_and_remove_is_decided_by_precedence_not_by_a_seventh_state(self):
        cases = self.evolution_cases()
        both = [case for case in cases
                if {"member_added", "member_removed"} <= set(case["changes"])]
        self.assertTrue(both, "no evolution case changes membership in both directions")
        for case in both:
            with self.subTest(case=case["id"]):
                self.assertEqual(evolution_class(case["changes"]), "SUBTRACTIVE")
                self.assertNotIn("MIXED", EVOLUTION_CLASSES)
                relabelled = [dict(case, result="MIXED") if row is case else row for row in cases]
                self.assertRaises(ValueError, check_evolution, relabelled)

    def test_re_coverage_requirement_can_fail(self):
        """Every class must have a witness, and losing that witness must refuse the run."""
        cases = self.evolution_cases()
        for label in EVOLUTION_CLASSES:
            survivors = [case for case in cases if case["result"] != label]
            with self.subTest(label=label):
                self.assertLess(len(survivors), len(cases), f"no case witnesses {label}")
                self.assertRaises(ValueError, check_evolution, survivors)

    # ---------------------------------------------------------------- semantic consistency

    def test_re_cross_field_rules_are_bounded(self):
        for target, over, under in (
                ("Automotive Ethernet", {"payload_bytes": 1501, "mtu_bytes": 1500},
                 {"payload_bytes": 1500, "mtu_bytes": 1500}),
                ("DDS", {"history_depth": 5, "samples_per_instance": 4},
                 {"history_depth": 4, "samples_per_instance": 4}),
                ("UDS", {"session": "safetySystem", "permitted_sessions": ["defaultDiagnostic",
                                                                          "extendedDiagnostic"]},
                 {"session": "extendedDiagnostic", "permitted_sessions": ["defaultDiagnostic",
                                                                          "extendedDiagnostic"]})):
            with self.subTest(target=target):
                self.assertTrue(consistent(target, under), "the admitted record was refused")
                self.assertFalse(consistent(target, over), f"{target} accepted an out-of-range record")

    def test_re_consistency_rules_cover_exactly_the_targets_that_claim_inconsistency(self):
        """A projection case named *-inconsistent is only refused if `consistent` answers for it."""
        rows = json.loads(Path("bindings/projections.json").read_text())
        needs = {row["target"] for row in rows
                 if any(name.endswith("-inconsistent") for name in row["conformance_cases"])}
        self.assertEqual(needs, set(SPANS) | {"Automotive Ethernet", "DDS", "UDS"})

    # ---------------------------------------------------------------- enforcement register

    def test_re_enforcement_binds_review_kind_to_level(self):
        trace = [{"id": "R1", "review": "external"}, {"id": "R2", "review": "manual"},
                 {"id": "R3", "review": "regression"}]
        enforcement({"R1": "EXTERNAL", "R2": "MANUAL", "R3": "SEMANTIC"}, trace)
        broken = {
            "external review recorded as automatically enforced":
                {"R1": "SEMANTIC", "R2": "MANUAL", "R3": "SEMANTIC"},
            "manual review recorded as externally qualified":
                {"R1": "EXTERNAL", "R2": "EXTERNAL", "R3": "SEMANTIC"},
            "obligation with no enforcement row": {"R1": "EXTERNAL", "R2": "MANUAL"},
            "level outside the closed vocabulary":
                {"R1": "EXTERNAL", "R2": "MANUAL", "R3": "BEST_EFFORT"},
            "enforcement row with no obligation":
                {"R1": "EXTERNAL", "R2": "MANUAL", "R3": "SEMANTIC", "R4": "MANUAL"},
        }
        for label, rows in broken.items():
            with self.subTest(case=label):
                self.assertRaises(ValueError, enforcement, rows, trace)

    def test_re_shipped_enforcement_register_passes(self):
        trace = json.loads(Path("governance/requirements-traceability.json").read_text())["obligations"]
        rows = json.loads(Path("governance/enforcement.json").read_text())
        enforcement(rows, trace)
        self.assertTrue(any(row["review"] in ("external", "manual") for row in trace),
                        "the external/manual limb is unreachable with this register")
