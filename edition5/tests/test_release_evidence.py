import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from release_checks import check_decisions, check_evolution, consistent, SPANS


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
