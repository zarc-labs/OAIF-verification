"""Adversarial data mutations for the edition 5 evidence register."""
import unittest
from review import check_packages, check_projections, read


class Evidence(unittest.TestCase):
    def test_incomplete_engineering(self):
        scope = read("governance/edition5-scope.json")
        scope["work_packages"]["WP06"]["state"] = "PARTIAL"
        self.assertRaises(ValueError, check_packages, scope)

    def test_approval_is_not_inferred(self):
        scope = read("governance/edition5-scope.json")
        scope["work_packages"]["WP11"]["state"] = "COMPLETE"
        self.assertRaises(ValueError, check_packages, scope)

    def test_ambiguous_register(self):
        scope = read("governance/edition5-scope.json")
        scope["review_work_packages"] = scope["work_packages"]
        self.assertRaises(ValueError, check_packages, scope)

    def test_bad_projection_evidence(self):
        rows = read("bindings/projections.json")
        cases = read("conformance/projection-cases.json")["cases"]
        profiles = set(read("schemas/profiles.json")["profiles"]) | {"core"}
        obligations = {x["id"] for x in read("governance/requirements-traceability.json")["obligations"]}
        for field in ("applicable_profiles", "semantic_obligations", "conformance_cases"):
            with self.subTest(field=field):
                bad = dict(rows[0], **{field:["unknown"]})
                self.assertRaises(ValueError, check_projections, [bad]+rows[1:], cases, profiles, obligations)
        cases[0]["input"] = {}
        self.assertRaises(ValueError, check_projections, rows, cases, profiles, obligations)
