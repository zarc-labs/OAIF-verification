"""Clause-level regressions for the declared semantic primitives."""
import unittest
from oaif import semantics as rules
from oaif.contract import InvalidContract
from review import gates, read


class Semantics(unittest.TestCase):
    def test_boolean(self):
        for v in (True, False):
            self.assertIs(rules.check_boolean(v, "bool"), v)
        for v in (1, 0, "true", None):
            self.assertRaises(InvalidContract, rules.check_boolean, v, "bool")

    def test_grid(self):
        rules.fixed_grid(8, True, "1", "0")
        for width, scale in ((7, "1"), (8, "0"), (16, "-1")):
            self.assertRaises(InvalidContract, rules.fixed_grid, width, True, scale, "0")

    def test_timestamp(self):
        rules.check_timestamp("2024-02-29T10:20:30Z")
        for v in ("2025-02-29T10:20:30Z", "2024-02-29T10:20:60Z", "2024-02-29T10:20:30+01:00"):
            self.assertRaises(InvalidContract, rules.check_timestamp, v)

    def test_rotation(self):
        rules.check_quaternion(["1","0","0","0"])
        self.assertRaises(InvalidContract, rules.check_quaternion, ["1","0","1","0"])

    def test_quality(self):
        self.assertEqual(rules.check_quality("CHECKED"), "CHECKED")
        self.assertRaises(InvalidContract, rules.check_quality, "CERTIFIED")

    def test_validity(self):
        self.assertEqual(len(set(rules.VALIDITY_FORMS.values())), len(rules.VALIDITY_FORMS))
        self.assertRaises(InvalidContract, rules.check_validity_token, "unspecified")

    def test_dependencies(self):
        a,b="org.example.alpha","org.example.beta"
        rules.dependency_order([[a,b]])
        self.assertRaises(InvalidContract, rules.dependency_order, [[a,b],[b,a]])

    def test_variant(self):
        key=lambda p: rules.variant_key("org.example.alpha","1.0.0",p)
        self.assertEqual(key(["ai","agent"]),key(["agent","ai"]))
        self.assertRaises(InvalidContract,key,["ai","ai"])

    def test_gate_confusion(self):
        for name in read("governance/release-gates.json")["gates"]:
            doc=read("governance/release-gates.json")
            doc["gates"][name]="LOCAL_PASS" if name=="design_baseline_freeze" else "FROZEN"
            self.assertRaises(InvalidContract,gates,doc)
