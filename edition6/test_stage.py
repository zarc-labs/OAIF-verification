"""Guard tests for stage.py and the committed source lock.

Every refusal below is exercised against a perturbed copy of the real lock, so a guard that
stopped working turns this suite red. Nothing here writes into overlay/: the census guard needs
a staging copy and runs inside a temporary directory.
"""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import stage  # noqa: E402

LOCK = json.loads((ROOT / "source-lock.json").read_text(encoding="utf-8"))
PROFILE_KEYS = ("id", "profile", "profile_version", "exercise_kind", "state",
                "evidence_basis", "qualification", "qualification_state", "scope")


def rows(lock):
    return [row["path"] for row in lock["files"]]


class CommittedLock(unittest.TestCase):
    def test_the_committed_lock_verifies_against_the_committed_overlay(self):
        files = stage.manifest_paths(copy.deepcopy(LOCK))
        self.assertEqual(len(files), len(LOCK["files"]))
        self.assertEqual(len(files), 48)
        self.assertEqual(sorted(p for p, _ in files), rows(LOCK))
        for path, data in files:
            self.assertEqual(data, (ROOT / "overlay" / path).read_bytes())
            self.assertTrue(data, f"transferred overlay file is empty: {path}")

    def test_every_recorded_identity_is_recomputed_from_the_transfer_bytes(self):
        # Positive control for the digest guard: the recorded tuple must equal what stage.py
        # computes, and it must not equal the same file with one byte appended.
        row = LOCK["files"][0]
        data = (ROOT / "overlay" / row["path"]).read_bytes()
        self.assertEqual(stage.identity(data), (row["sha256"], row["git_blob_sha1"], row["bytes"]))
        self.assertNotEqual(stage.identity(data + b" "), (row["sha256"], row["git_blob_sha1"], row["bytes"]))

    def test_identity_matches_git_blob_hashing(self):
        # Cross-checked against git itself, not against a second copy of the same formula.
        for data in (b"", b"OAIF\n", b"\xff\xfe blob", b"x" * 4096):
            run = subprocess.run(["git", "hash-object", "-t", "blob", "--stdin"], input=data,
                                 capture_output=True, cwd=str(ROOT))
            self.assertEqual(run.returncode, 0, run.stderr.decode())
            self.assertEqual(stage.identity(data)[1], run.stdout.decode().strip())
            self.assertEqual(stage.identity(data)[0], hashlib.sha256(data).hexdigest())
            self.assertEqual(stage.identity(data)[2], len(data))
        self.assertEqual(stage.identity(b"")[1], "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")

    def test_profile_archive_records_a_limitation_for_every_pinned_profile(self):
        profiles = LOCK["native_profiles"]
        self.assertEqual(len(profiles), 50)
        for row in profiles:
            for key in PROFILE_KEYS:
                self.assertIsInstance(row[key], str, f"{row['profile']} lacks {key}")
                self.assertTrue(row[key].strip(), f"{row['profile']} has an empty {key}")
            self.assertEqual(row["qualification_state"], "NOT_ASSESSED_BY_REFERENCE_TOOL")
            self.assertEqual(row["state"], "EXECUTABLE_SLICE")


class Refusals(unittest.TestCase):
    def refuse(self, mutate, message):
        lock = copy.deepcopy(LOCK)
        mutate(lock)
        with self.assertRaises(ValueError) as caught:
            stage.manifest_paths(lock)
        self.assertIn(message, str(caught.exception))

    def test_unrecognized_format(self):
        self.refuse(lambda lock: lock.update(format="oaif-verification.source-lock.v2"),
                    "unrecognized transfer lock")

    def test_repository_redirect(self):
        self.refuse(lambda lock: lock.update(repository="someone-else/OAIF"),
                    "does not name the pinned upstream repository")
        self.refuse(lambda lock: lock.pop("repository"),
                    "does not name the pinned upstream repository")

    def test_missing_scope_limitation(self):
        self.refuse(lambda lock: lock.update(scope="   "), "must record the historical scope limitation")
        self.refuse(lambda lock: lock.pop("scope"), "must record the historical scope limitation")

    def test_inexact_source_identities(self):
        self.refuse(lambda lock: lock.update(origin_revision="375c3186"), "exact Git object names")
        self.refuse(lambda lock: lock.update(origin_revision=LOCK["origin_revision"].upper()),
                    "exact Git object names")
        self.refuse(lambda lock: lock.update(origin_tree="../refs/tags/v4.0.0"), "exact Git object names")

    def test_profile_archive_is_incomplete(self):
        self.refuse(lambda lock: lock["native_profiles"].pop(), "archive is incomplete")
        self.refuse(lambda lock: lock["native_profiles"].append(copy.deepcopy(lock["native_profiles"][0])),
                    "archive is incomplete")
        duplicate = lambda lock: lock["native_profiles"][1].update(profile=lock["native_profiles"][0]["profile"])
        self.refuse(duplicate, "archive is incomplete")
        self.refuse(lambda lock: lock["native_profiles"][1].update(id=lock["native_profiles"][0]["id"]),
                    "archive is incomplete")

    def test_profile_record_fields_are_required(self):
        for key in PROFILE_KEYS:
            def blank(lock, key=key):
                lock["native_profiles"][7][key] = ""
            self.refuse(blank, f"incomplete native reference profile record: {key}")
            def drop(lock, key=key):
                del lock["native_profiles"][7][key]
            self.refuse(drop, f"incomplete native reference profile record: {key}")

    def test_profile_record_must_be_an_object(self):
        self.refuse(lambda lock: lock["native_profiles"].__setitem__(3, "AUTOSAR-FO"),
                    "every native reference profile must be a recorded object")
        self.refuse(lambda lock: lock.update(native_profiles={"AUTOSAR-FO": {}}),
                    "every native reference profile must be a recorded object")

    def test_rewritten_qualification_claim_is_refused(self):
        self.refuse(lambda lock: lock["native_profiles"][9].update(
            qualification_state="QUALIFIED_BY_REFERENCE_TOOL"), "contradicts the recorded limitation")
        self.refuse(lambda lock: lock["native_profiles"][9].update(state="QUALIFIED"),
                    "contradicts the recorded limitation")
        self.refuse(lambda lock: lock["native_profiles"][9].update(exercise_kind="PRODUCTION"),
                    "contradicts the recorded limitation")
        self.refuse(lambda lock: lock["native_profiles"][9].update(evidence_basis="DEVICE_FIELD_RUN"),
                    "contradicts the recorded limitation")

    def test_transfer_paths_are_closed_and_canonical(self):
        for rel in ("../stage.py", "/etc/passwd", ".\\oaif\\x.py", "./oaif/x.py",
                    "oaif//x.py", "oaif/x.py/"):
            def escape(lock, rel=rel):
                lock["files"][0]["path"] = rel
                lock["files"].sort(key=lambda row: row["path"])
            self.refuse(escape, "unsafe transfer path")

    def test_recorded_bytes_must_match_the_transfer(self):
        def flip_sha256(lock):
            lock["files"][2]["sha256"] = "0" * 64
        self.refuse(flip_sha256, "source digest mismatch")

        def flip_blob(lock):
            lock["files"][2]["git_blob_sha1"] = "0" * 40
        self.refuse(flip_blob, "source digest mismatch")

        def flip_size(lock):
            lock["files"][2]["bytes"] += 1
        self.refuse(flip_size, "source digest mismatch")

    def test_recorded_file_must_exist(self):
        def vanish(lock):
            lock["files"][-1]["path"] = "oaif/never-transferred.py"
            lock["files"].sort(key=lambda row: row["path"])
        self.refuse(vanish, "missing or unsafe overlay file")

    def test_unrecorded_overlay_file_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(ROOT / "stage.py", root / "stage.py")
            shutil.copy(ROOT / "source-lock.json", root / "source-lock.json")
            shutil.copytree(ROOT / "overlay", root / "overlay")
            base = subprocess.run([sys.executable, "-B", str(root / "stage.py")], capture_output=True,
                                  text=True, cwd=str(root))
            self.assertEqual(base.returncode, 0, base.stdout + base.stderr)
            self.assertIn("SOURCE_LOCK_VERIFIED", base.stdout)
            (root / "overlay" / "unrecorded-addition.txt").write_text("staged without a record\n",
                                                                     encoding="utf-8")
            drift = subprocess.run([sys.executable, "-B", str(root / "stage.py")], capture_output=True,
                                   text=True, cwd=str(root))
            self.assertNotEqual(drift.returncode, 0, "an unrecorded overlay file was accepted")
            self.assertIn("unrecorded overlay files or missing paths", drift.stderr)
            (root / "overlay" / "unrecorded-addition.txt").unlink()
            (root / "overlay" / "requirements-verification.txt").write_bytes(
                b"altered in place without a lock update\n")
            altered = subprocess.run([sys.executable, "-B", str(root / "stage.py")], capture_output=True,
                                     text=True, cwd=str(root))
            self.assertNotEqual(altered.returncode, 0, "altered overlay bytes were accepted")
            self.assertIn("source digest mismatch", altered.stderr)

    def test_a_checkout_inside_the_repository_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            stage.stage(ROOT, LOCK, [])
        self.assertIn("separate disposable OAIF checkout", str(caught.exception))
        with self.assertRaises(ValueError):
            stage.stage(ROOT / "overlay", LOCK, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
