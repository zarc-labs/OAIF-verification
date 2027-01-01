"""Negative controls for release-source identity checks."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from source_identity import CHECKER_FILES, verify


class SourceIdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.verifier, self.specification, self.pinned = (
            root / name for name in ("verifier", "specification", "pinned")
        )
        for path in (self.verifier, self.specification, self.pinned):
            (path / "clean-release").mkdir(parents=True)
        self.lock = {"repository": "zarc-labs/OAIF", "versionSource": "VERSION", "version": "7.0.0",
                     "commit": "1" * 40, "tree": "2" * 40, "verifierSource": "3" * 40}
        self.release = {"versionSource": "VERSION",
                        "dependencies": {"verifierRevision": "3" * 40,
                                         "verifierRef": "refs/heads/oaif-contract-domain-catalog"}}
        self.write_lock()
        self.write_release()
        (self.specification / "VERSION").write_text("7.0.0\n", encoding="utf-8")
        for path in (self.verifier, self.pinned):
            for name in CHECKER_FILES:
                (path / "clean-release" / name).write_bytes(name.encode())
        self.identities = {(self.specification, "HEAD"): "1" * 40,
                           (self.specification, "HEAD^{tree}"): "2" * 40,
                           (self.pinned, "HEAD"): "3" * 40,
                           (self.verifier, "HEAD"): "4" * 40}
        mock = patch("source_identity.git_identity", side_effect=lambda *args: self.identities[args])
        mock.start()
        clean = patch("source_identity.require_clean")
        self.clean = clean.start()
        self.addCleanup(clean.stop)
        self.addCleanup(mock.stop)

    def write_lock(self):
        (self.verifier / "source-lock.json").write_text(json.dumps(self.lock), encoding="utf-8")

    def write_release(self):
        (self.specification / "release.json").write_text(json.dumps(self.release), encoding="utf-8")

    def verify(self):
        return verify(self.verifier, self.specification, self.pinned)

    def test_exact_identity(self):
        report = self.verify()
        self.assertEqual(report["checkerIdentity"], "MATCHED")
        self.assertEqual(set(report["checkerSha256"]), set(CHECKER_FILES))
        self.assertEqual(report["specificationVersion"], "7.0.0")
        self.assertEqual(report["checkerRef"], "refs/heads/oaif-contract-domain-catalog")

    def test_refuse_version_drift(self):
        (self.specification / "VERSION").write_text("6.0.1\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Specification version does not match"):
            self.verify()

    def test_refuse_missing_version_declaration(self):
        (self.specification / "VERSION").unlink()
        with self.assertRaisesRegex(ValueError, "Missing version declaration"):
            self.verify()

    def test_refuse_lock_without_version(self):
        del self.lock["version"]
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "No usable source-lock version"):
            self.verify()

    def test_refuse_non_numeric_lock_version(self):
        self.lock["version"] = "latest"
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "Invalid source-lock version"):
            self.verify()

    def test_refuse_absent_verifier_revision_field(self):
        del self.release["dependencies"]["verifierRevision"]
        self.write_release()
        with self.assertRaisesRegex(ValueError, "No usable release manifest verifierRevision"):
            self.verify()

    def test_refuse_absent_dependencies_block(self):
        del self.release["dependencies"]
        self.write_release()
        with self.assertRaisesRegex(ValueError, "no usable dependencies block"):
            self.verify()

    def test_refuse_absent_version_source_field(self):
        del self.release["versionSource"]
        self.write_release()
        with self.assertRaisesRegex(ValueError, "No usable release manifest versionSource"):
            self.verify()

    def test_refuse_missing_frozen_checker_file(self):
        (self.pinned / "clean-release" / "requirements.txt").unlink()
        with self.assertRaisesRegex(ValueError, "Missing frozen checker file"):
            self.verify()

    def test_refuse_missing_active_checker_file(self):
        (self.verifier / "clean-release" / "requirements.txt").unlink()
        with self.assertRaisesRegex(ValueError, "Missing active checker file"):
            self.verify()

    def test_refuse_dirty_checkout(self):
        self.clean.side_effect = ValueError("Dirty checkout")
        with self.assertRaisesRegex(ValueError, "Dirty checkout"):
            self.verify()

    def test_refuse_wrong_commit(self):
        self.identities[self.specification, "HEAD"] = "5" * 40
        with self.assertRaisesRegex(ValueError, "Specification commit"):
            self.verify()

    def test_refuse_wrong_tree(self):
        self.identities[self.specification, "HEAD^{tree}"] = "5" * 40
        with self.assertRaisesRegex(ValueError, "Specification tree"):
            self.verify()

    def test_refuse_replaced_pin(self):
        self.release["dependencies"]["verifierRevision"] = "5" * 40
        self.write_release()
        with self.assertRaisesRegex(ValueError, "frozen pin"):
            self.verify()

    def test_refuse_wrong_pinned_checkout(self):
        self.identities[self.pinned, "HEAD"] = "5" * 40
        with self.assertRaisesRegex(ValueError, "Pinned verifier checkout"):
            self.verify()

    def test_refuse_checker_or_requirements_drift(self):
        for name in CHECKER_FILES:
            with self.subTest(name=name):
                path = self.verifier / "clean-release" / name
                path.write_bytes(b"replaced")
                with self.assertRaisesRegex(ValueError, "Active checker differs"):
                    self.verify()
                path.write_bytes(name.encode())

    def test_refuse_wrong_lock_repository(self):
        self.lock["repository"] = "example/OAIF"
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "Unexpected source-lock"):
            self.verify()

    def test_refuse_invalid_hash(self):
        self.lock["verifierSource"] = "main"
        self.write_lock()
        with self.assertRaisesRegex(ValueError, "Invalid source-lock verifierSource"):
            self.verify()

    def test_refuse_wrong_version_source(self):
        self.release["versionSource"] = "OTHER"
        self.write_release()
        with self.assertRaisesRegex(ValueError, "version source"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
