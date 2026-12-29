"""Synthetic controls for the per-work-package release-approval record verifier (issue #14).

Every fixture in this file is invented at test runtime inside a `tempfile.TemporaryDirectory` and removed with
it: no real release-approval evidence is read, written, renamed or vouched for, no committed file under
`release-evidence/` is touched, and no human being is named as a reviewer, approver or decision-maker -- the
actors are `fixture-*` tokens and the roles are the vocabulary the gate itself names. Nothing here records an
approval, and a green run does not mean a release is authorised: `test_accept_path_reports_no_automation_authority`
pins that the pass path still answers `publication_authorized_by_automation` as `False`, which is the posture
`release_checks.py` states in its own docstring ("Human authority is assessed in the evidence review").

Why this file exists separately from `test_release_evidence.py`: that module imports `oaif.contract`, so it only
imports inside a full specification tree, and this repository carries none -- which is the mechanical half of the
gap in issue #14. `release_checks.py` now binds that import lazily -- in `_load_oracle()` and a module
`__getattr__` -- so this module
imports on the standard library alone and a CI step can execute the verifier's logic without the pinned native
environment. `test_imports_without_a_specification_tree` pins that property so it cannot quietly regress.

Each refusal below is paired with a positive control on the *same* fixture: the mutation is applied, the exact
refusal label is asserted, then the mutation is reversed and the same directory is required to accept. A case
that refuses for some reason other than the limb it claims, or whose repair does not restore the accept path,
turns `refuse_then_repair` red rather than passing vacuously.
"""
import hashlib
import inspect
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import release_checks
from release_checks import check_decisions

WP_IDS = ("WP08", "WP09", "WP11")
ROLES = {"WP08": "independent_specification_reviewer", "WP09": "rights_owner",
         "WP11": "project_owner"}
MANUAL = {"OAIF2-024": "fixture_reviewer"}
ACCEPTED = "EVIDENCE_RECORDS_VALID"
OTHER_EDITION = "6.0.0"


def record_body(revision, key):
    """Synthetic released-record bytes: prose that names the revision the gate looks for."""
    return ("Synthetic fixture, not evidence. Work package " + key
            + " released record body. revision=" + revision + "\n").encode()


class Fixture:
    """One synthetic evidence directory plus the `decisions.json` that describes it."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.revision = "a" * 40
        self.verifier = "b" * 40
        self.version = "5.0.0"
        self.manual = dict(MANUAL)
        self.rows = {}
        self.evidence = {}
        for key in WP_IDS + tuple(self.manual):
            body = record_body(self.revision, key)
            self.evidence[key] = body
            role = self.manual[key] if key in self.manual else ROLES[key]
            self.rows[key] = dict(
                actor="fixture-" + key, revision=self.revision,
                role=role, rationale="recorded rationale",
                result="APPROVED", sha256=hashlib.sha256(body).hexdigest())
            self.write(key)
        self.call = dict(revision=self.revision, verifier=self.verifier, manual=self.manual)
        self.save()

    def write(self, key):
        (self.directory / (key + ".md")).write_bytes(self.evidence[key])

    def save(self):
        (self.directory / "decisions.json").write_text(json.dumps(
            dict(version=self.version, revision=self.revision, verifier=self.verifier,
                 decisions=self.rows), indent=2) + "\n", encoding="utf-8")

    def check(self, **override):
        call = dict(self.call)
        call.update(override)
        self.save()
        return check_decisions(self.directory, **call)


class ReportedSymlinkPath:
    """`pathlib.Path` stand-in that reports one named child as a symbolic link.

    Only `is_symlink()` is simulated; `is_file()`, `read_bytes()` and `open()` delegate to the real path, so
    what the verifier trips over is still the `not evidence.is_symlink()` limb. Used on hosts that forbid an
    unprivileged process from creating a symlink, where the real-symlink case cannot be staged at all.
    """

    def __init__(self, path, links=frozenset()):
        self._path = Path(path)
        self._links = frozenset(links)

    def __truediv__(self, other):
        return ReportedSymlinkPath(self._path / other, self._links)

    def is_symlink(self):
        return self._path.name in self._links or self._path.is_symlink()

    def __getattr__(self, item):
        return getattr(self._path, item)


class DecisionVerifier(unittest.TestCase):
    maxDiff = None

    def accept(self, fixture, **call):
        verdict = fixture.check(**call)
        self.assertEqual(ACCEPTED, verdict["status"])
        self.assertFalse(verdict["publication_authorized_by_automation"])
        return verdict

    def refuse(self, fixture, label, **call):
        """Assert the fixture is refused with exactly `label` (not merely with some ValueError)."""
        with self.assertRaises(ValueError) as raised:
            fixture.check(**call)
        self.assertEqual(label, str(raised.exception))

    def refuse_then_repair(self, name, defect, label):
        """One limb: the mutated fixture is refused by name, the repaired same fixture accepts."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            self.accept(fixture)
            undo = defect(fixture)
            with self.subTest(name):
                self.refuse(fixture, label)
                undo()
                self.accept(fixture)

    def test_imports_without_a_specification_tree(self):
        # The gap in issue #14 is not only that nothing calls the verifier, it is that importing it demanded a
        # full OAIF tree. That is now a pinned property instead of an accident of import order: the contract
        # grammar is bound on first use, never at import, so loading this module cannot need it.
        for name in ("check_decisions", "check_evolution", "consistent", "enforcement", "SPANS"):
            self.assertTrue(hasattr(release_checks, name), name)
        for name in ("validate", "InvalidContract", "declaration_diff", "evolution_class"):
            self.assertNotIn(name, vars(release_checks), name + " is bound at module scope again")

    def test_accept_path_reports_no_automation_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            verdict = fixture.check()
            self.assertEqual({"status": ACCEPTED, "revision": fixture.revision,
                              "verifier": fixture.verifier, "decisions": sorted(fixture.rows),
                              "publication_authorized_by_automation": False}, verdict)
            self.assertIs(False, verdict["publication_authorized_by_automation"])

    def test_accept_path_needs_every_work_package_and_manual_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            self.assertEqual(["OAIF2-024", "WP08", "WP09", "WP11"], self.accept(fixture)["decisions"])
            for key, role in ROLES.items():
                self.assertEqual(role, fixture.rows[key]["role"])
            self.assertEqual(MANUAL["OAIF2-024"], fixture.rows["OAIF2-024"]["role"])

    # ---- target binding ------------------------------------------------------------------------------

    def test_revision_target_mismatch(self):
        def defect(fixture):
            original = fixture.call["revision"]
            fixture.call["revision"] = "c" * 40
            return lambda: fixture.call.update(revision=original)
        self.refuse_then_repair("revision target", defect, "decision target mismatch")

    def test_verifier_target_mismatch(self):
        def defect(fixture):
            original = fixture.call["verifier"]
            fixture.call["verifier"] = "d" * 40
            return lambda: fixture.call.update(verifier=original)
        self.refuse_then_repair("verifier target", defect, "decision target mismatch")

    def test_default_expected_version_is_still_the_fifth_edition(self):
        # Changing this default would change what the only live caller, review.py:228, answers about real
        # records. The era is meant to be selectable, not silently advanced.
        self.assertEqual("5.0.0", inspect.signature(check_decisions).parameters["expected_version"].default)

        def defect(fixture):
            fixture.version = OTHER_EDITION
            return lambda: setattr(fixture, "version", "5.0.0")
        self.refuse_then_repair("fifth-edition record under the default", defect,
                                "decision target mismatch")

    def test_other_edition_accepted_only_when_named(self):
        """The era is a parameter now: naming it accepts, omitting it keeps refusing (no live default moves)."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            fixture.version = OTHER_EDITION
            self.refuse(fixture, "decision target mismatch")
            self.accept(fixture, expected_version=OTHER_EDITION)
            # Positive control in the other direction: a wrong name is still refused, so the parameter is a
            # binding and not a switch that accepts anything.
            self.refuse(fixture, "decision target mismatch", expected_version="7.0.0")
            self.refuse(fixture, "decision target mismatch", expected_version=None)

    # ---- record coverage ---------------------------------------------------------------

    def test_missing_work_package_id(self):
        def defect(fixture):
            held = fixture.rows.pop("WP09")
            return lambda: fixture.rows.update(WP09=held)
        self.refuse_then_repair("absent WP09", defect, "decision coverage")

    def test_missing_manual_reviewed_id(self):
        def defect(fixture):
            held = fixture.rows.pop("OAIF2-024")
            return lambda: fixture.rows.update(**{"OAIF2-024": held})
        self.refuse_then_repair("absent manual id", defect, "decision coverage")

    def test_unrecorded_extra_id(self):
        def defect(fixture):
            fixture.rows["WP10"] = dict(fixture.rows["WP09"])
            return lambda: fixture.rows.pop("WP10")
        self.refuse_then_repair("extra WP10", defect, "decision coverage")

    # ---- per-record fields ---------------------------------------------------------------

    def test_row_revision_drift(self):
        def defect(fixture):
            original = fixture.rows["WP09"]["revision"]
            fixture.rows["WP09"]["revision"] = "c" * 40
            return lambda: fixture.rows["WP09"].update(revision=original)
        self.refuse_then_repair("row revision drift", defect, "WP09")

    def test_result_not_approved(self):
        def defect(fixture):
            original = fixture.rows["WP11"]["result"]
            fixture.rows["WP11"]["result"] = "DECLINED"
            return lambda: fixture.rows["WP11"].update(result=original)
        self.refuse_then_repair("declined result", defect, "WP11")

    def test_blank_required_fields(self):
        for key, field in (("WP08", "actor"), ("WP09", "role"), ("WP11", "rationale"),
                           ("WP08", "sha256"), ("WP09", "actor")):
            with self.subTest(field + " blank on " + key):
                def defect(fixture, key=key, field=field):
                    original = fixture.rows[key][field]
                    fixture.rows[key][field] = "   "
                    return lambda: fixture.rows[key].update({field: original})
                self.refuse_then_repair(field + " blank", defect, key)

    def test_non_string_required_field(self):
        def defect(fixture):
            original = fixture.rows["WP11"]["actor"]
            fixture.rows["WP11"]["actor"] = 11
            return lambda: fixture.rows["WP11"].update(actor=original)
        self.refuse_then_repair("actor not a string", defect, "WP11")

    def test_role_outside_the_table(self):
        def defect(fixture):
            original = fixture.rows["WP08"]["role"]
            fixture.rows["WP08"]["role"] = "project_owner"
            return lambda: fixture.rows["WP08"].update(role=original)
        self.refuse_then_repair("independent reviewer role", defect, "WP08")

    def test_manual_id_role_must_name_the_recorded_owner(self):
        def defect(fixture):
            original = fixture.rows["OAIF2-024"]["role"]
            fixture.rows["OAIF2-024"]["role"] = "rights_owner"
            return lambda: fixture.rows["OAIF2-024"].update(role=original)
        self.refuse_then_repair("manual owner role", defect, "OAIF2-024")

    # ---- the evidence files themselves ---------------------------------------------------

    def test_evidence_file_absent(self):
        def defect(fixture):
            (fixture.directory / "WP09.md").unlink()
            return lambda: fixture.write("WP09")
        self.refuse_then_repair("WP09.md absent", defect, "WP09")

    def test_evidence_path_is_a_directory(self):
        def defect(fixture):
            path = fixture.directory / "WP11.md"
            path.unlink()
            path.mkdir()
            return lambda: (path.rmdir(), fixture.write("WP11"))
        self.refuse_then_repair("WP11.md is a directory", defect, "WP11")

    def test_evidence_file_symlink(self):
        """A released record must be a real file, not a link to bytes held elsewhere.

        The linked path reads as a present file carrying the recorded bytes and the recorded digest, so the
        only clause that can refuse it is `not evidence.is_symlink()`; deleting that clause turns this case
        red rather than leaving it to be caught by the file-presence check.
        """
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            held = Path(tmp) / "elsewhere.md"
            held.write_bytes(fixture.evidence["WP09"])
            link = fixture.directory / "WP09.md"
            link.unlink()
            try:
                os.symlink(held, link)
            except OSError:
                # Windows refuses an unprivileged SeCreateSymbolicLinkRight, so no link can be staged here.
                # The limb is then driven by a stand-in that reports a symlink while every read, including
                # is_file(), goes to the real file that stays on disk. The patch is scoped to the assertion.
                fixture.write("WP09")
                with mock.patch.object(release_checks, "Path",
                                       lambda path: ReportedSymlinkPath(path, {"WP09.md"})):
                    with self.subTest("reported symlink (host forbids creating one)"):
                        self.refuse(fixture, "WP09")
                self.accept(fixture)
                return
            with self.subTest("real symlink"):
                self.assertTrue(link.is_symlink())
                self.assertTrue(link.is_file())
                self.assertEqual(fixture.evidence["WP09"], link.read_bytes())
                self.refuse(fixture, "WP09")
                link.unlink()
                fixture.write("WP09")
                self.accept(fixture)

    def test_evidence_hard_link_is_accepted(self):
        # Positive control for the clause above: the gate refuses links that redirect elsewhere, not files it
        # did itself write. A hard link is a real directory entry with the recorded bytes, so it accepts.
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Fixture(tmp)
            held = Path(tmp) / "held.md"
            held.write_bytes(fixture.evidence["WP11"])
            link = fixture.directory / "WP11.md"
            link.unlink()
            os.link(held, link)
            self.assertTrue(link.is_file())
            self.assertFalse(link.is_symlink())
            self.accept(fixture)

    def test_evidence_content_omits_the_revision(self):
        def defect(fixture):
            body = b"Synthetic fixture, not evidence. A released record with no revision binding.\n"
            fixture.evidence["WP11"] = body
            fixture.write("WP11")
            fixture.rows["WP11"]["sha256"] = hashlib.sha256(body).hexdigest()
            return lambda: (fixture.evidence.update(WP11=record_body(fixture.revision, "WP11")),
                            fixture.write("WP11"),
                            fixture.rows["WP11"].update(
                                sha256=hashlib.sha256(fixture.evidence["WP11"]).hexdigest()))
        self.refuse_then_repair("content omits revision", defect, "WP11")

    def test_evidence_digest_mismatch(self):
        def defect(fixture):
            original = fixture.rows["WP08"]["sha256"]
            fixture.rows["WP08"]["sha256"] = hashlib.sha256(b"some other bytes").hexdigest()
            return lambda: fixture.rows["WP08"].update(sha256=original)
        self.refuse_then_repair("digest mismatch", defect, "WP08")

    def test_edited_evidence_file_fails_both_clauses(self):
        def defect(fixture):
            (fixture.directory / "WP09.md").write_bytes(b"edited after the record was made")
            return lambda: fixture.write("WP09")
        self.refuse_then_repair("edited file", defect, "WP09")

    # ---- independence of the reviewer from the owner -------------------------------------

    def test_reviewer_and_owner_identical(self):
        def defect(fixture):
            original = fixture.rows["WP08"]["actor"]
            fixture.rows["WP08"]["actor"] = fixture.rows["WP11"]["actor"]
            return lambda: fixture.rows["WP08"].update(actor=original)
        self.refuse_then_repair("same actor", defect,
                               "independent reviewer and owner must be distinct")

    def test_reviewer_and_owner_differ_only_in_case(self):
        def defect(fixture):
            original = fixture.rows["WP08"]["actor"]
            fixture.rows["WP08"]["actor"] = "  " + fixture.rows["WP11"]["actor"].upper() + " "
            return lambda: fixture.rows["WP08"].update(actor=original)
        self.refuse_then_repair("case-folded same actor", defect,
                               "independent reviewer and owner must be distinct")


if __name__ == "__main__":
    unittest.main()
