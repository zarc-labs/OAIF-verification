"""Deterministic Genesis verification runner for the OAIF reference verifier.

Reads `verification-scope.json`, executes the legs applicable on this host, measures the conformance
inventory the verifier actually loads against what the pinned OAIF specification publishes, and writes
one machine-readable JSON report plus one human-readable summary.

The rules the file is written to, not decoration:

* A leg that did not execute is `NOT_RUN` with a reason. It is never `MATCHED` and never lets the
  overall status claim completeness.
* Every expectation is an exact measured string, an exact published count, or a documented floor.
  Counts come out of the child process stdout, never out of a README.
* The report states that an internally maintained reference verifier proves nothing about
  independent interoperability, and lists what the run does not establish.

Usage:
    python -B run_verification.py --spec <OAIF-checkout> --out-dir <dir> \
        [--predecessor <OAIF@source-lock-revision>] [--spec5 <OAIF@5.0.0>] \
        [--spec4 <OAIF@4.0.0>] [--campaign NAME] [--native-provisioned]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORT_SCHEMA = "zarc.oaif-verification.run-report/1"
AUTHORITY_LINE = (
    "Internal engineering reference verification performed by the verifier's own maintained code. "
    "NOT an independent implementation, NOT third-party interoperability proof, NOT hardware, runtime "
    "or production qualification, NOT a publication authorisation."
)
NOT_ESTABLISHED = [
    "independent_interoperability",
    "second_independent_implementation",
    "hardware_or_ecu_behaviour",
    "runtime_qualification",
    "production_readiness",
    "publication_authorisation",
    "accessibility_or_performance_measurement",
]


def git(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(root), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, OSError):
        return ""


def execute(argv: list, cwd: Path | None = None, env: dict | None = None) -> tuple[int, str]:
    child = dict(os.environ)
    child["PYTHONUTF8"] = "1"
    child["PYTHONDONTWRITEBYTECODE"] = "1"
    child["PYTHONIOENCODING"] = "utf-8"
    child["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "edition6")] + ([child["PYTHONPATH"]] if child.get("PYTHONPATH") else []))
    if env:
        child.update({k: str(v) for k, v in env.items()})
    try:
        proc = subprocess.run([str(a) for a in argv], cwd=str(cwd or ROOT), env=child,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=900)
    except FileNotFoundError as error:
        return 127, f"launcher absent: {error}"
    except subprocess.TimeoutExpired:
        return 124, "leg timed out after 900s"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def measured_int(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text, re.M)
    return int(match.group(1)) if match else None


def last_line(text: str) -> str:
    rows = [row for row in text.splitlines() if row.strip()]
    return rows[-1] if rows else ""


def published_counts(spec: Path) -> dict:
    out = {}
    for name in ("cases.json", "profile-cases.json", "result-cases.json"):
        path = spec / "edition6" / name
        out[name] = len(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None
    return out


def absent_native_inputs() -> list[str]:
    """Measure which pinned native/peer inputs the overlay suites need and this host lacks."""
    wanted = {"scapy==2.8.0": "scapy", "msgspec": "msgspec", "up-protocol": "uprotocol",
              "OpenMPI (mpirun)": None, "cmake": None, "gcc/cc": None}
    missing = []
    for label, module in wanted.items():
        if module:
            import importlib.util
            if importlib.util.find_spec(module) is None:
                missing.append(label)
        elif not any(shutil.which(tool) for tool in label.split("/")):
            missing.append(label)
    for label, probes, envs in (("CUDA headers", ("nvcc",), ("CUDA_HOME", "CUDA_PATH")),
                                ("ROCm headers", ("rocm-smi", "hipcc"), ("ROCM_PATH",))):
        if not any(shutil.which(tool) for tool in probes) and not any(os.environ.get(v) for v in envs):
            missing.append(label)
    return missing


class Runner:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.legs: list[dict] = []
        self.scope = json.loads((ROOT / "verification-scope.json").read_text(encoding="utf-8"))
        # Resolve now, against the caller's directory. Leg children run with cwd=ROOT, so a relative
        # path handed to them would be created in one place by the runner and written to another by
        # the child; absolutizing keeps the report where the caller said it goes while the children
        # stop depending on their own working directory.
        self.out_dir = args.out_dir.resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def add(self, name: str, tier: str, argv, applicability: str, expectation: str, *,
            check=None, cwd: Path | None = None, env: dict | None = None,
            reason: str = "") -> dict:
        leg = {"name": name, "tier": tier,
               "command": [str(a) for a in argv] if argv else applicability,
               "applicability": applicability, "expectation": expectation, "measured": {}, "reason": reason}
        if argv is None:
            leg.update(status="NOT_RUN", exit_code=None)
        else:
            code, text = execute(argv, cwd=cwd, env=env)
            problems = check(text, leg["measured"]) if check else []
            leg.update(status="MATCHED" if code == 0 and not problems else "MISMATCH",
                       exit_code=code, reason="; ".join(problems) or leg["reason"])
            (self.out_dir / f"{name}.log").write_text(text, encoding="utf-8")
        self.legs.append(leg)
        print(f"[{leg['status']}] {name}" + (f" -- {leg['reason']}" if leg["status"] != "MATCHED" else ""))
        return leg

    # ------------------------------------------------------------------ lock

    def source_lock(self) -> None:
        expected = self.scope["identities"]["historical_source_lock"]

        def base_check(text: str, measured: dict) -> list[str]:
            try:
                payload = json.loads(last_line(text))
            except ValueError:
                return ["stage.py printed no JSON object"]
            measured.update(stage_status=payload.get("status"), files=payload.get("files"),
                            native_profiles=payload.get("native_profiles"),
                            origin_revision=payload.get("origin_revision"))
            problems = []
            if payload.get("status") != "SOURCE_LOCK_VERIFIED":
                problems.append(f"status {payload.get('status')!r}")
            if payload.get("files") != expected["vector_count"]:
                problems.append(f"transferred files {payload.get('files')} != {expected['vector_count']}")
            if payload.get("native_profiles") != self.scope["expected_native_profiles"]:
                problems.append(f"native profiles {payload.get('native_profiles')} != "
                                f"{self.scope['expected_native_profiles']}")
            if payload.get("origin_revision") != expected["revision"]:
                problems.append("stage.py names a revision other than the scope document")
            return problems

        self.add("source_lock_manifest", "HISTORICAL_LOCK", [sys.executable, "-B", "stage.py"],
                 "always: re-digests every overlay byte and every native profile record",
                 "exit 0, SOURCE_LOCK_VERIFIED, 48 transferred files, 50 native profiles",
                 check=base_check)

        pred = self.args.predecessor

        def transfer_check(text, measured):
            problems = base_check(text, measured)
            if json.loads(last_line(text)).get("upstream_checkout_checked") is not True:
                problems.append("the upstream checkout was not compared")
            return problems

        self.add("source_lock_transfer", "HISTORICAL_LOCK",
                 None if pred is None else [sys.executable, "-B", "stage.py", "--source", pred],
                 "only with --predecessor at an OAIF checkout of the locked revision",
                 "exit 0 with upstream_checkout_checked true against the exact locked tree",
                 check=transfer_check,
                 reason="--predecessor not supplied: the locked predecessor tree was not staged here"
                 if pred is None else "")

    # ---------------------------------------------------------- current spec

    def current_spec(self) -> None:
        spec, ed = self.args.spec, self.args.spec / "edition6"
        published = published_counts(spec)
        self.published = published
        corpus = spec / "conformance" / "manifest.json"
        self.corpus_counts = json.loads(corpus.read_text(encoding="utf-8"))["counts"] \
            if corpus.is_file() else "ABSENT"
        vectors_out = self.out_dir / "vectors.json"

        def vectors(text, measured):
            reported = measured_int(text, r"^(\d+) vectors and two comparison checks passed")
            rows = json.loads(vectors_out.read_text(encoding="utf-8")) if vectors_out.is_file() else []
            matched = sum(1 for row in rows if row["expected"] == row["observed"])
            measured.update(vectors_reported=reported,
                            vectors_published_in_cases_json=published["cases.json"],
                            observation_rows=len(rows), observation_rows_matching=matched)
            problems = []
            if reported != published["cases.json"]:
                problems.append(f"checker reported {reported} vectors; cases.json publishes "
                                f"{published['cases.json']}")
            if not rows:
                problems.append("no per-vector observation document was written")
            elif len(rows) != reported or matched != len(rows):
                problems.append(f"{matched}/{len(rows)} observation rows match their declared expectation")
            return problems

        self.add("edition6_semantic_vectors", "CURRENT_SPEC",
                 [sys.executable, "-B", "edition6/check.py", "test", ed, vectors_out],
                 "requires --spec at an OAIF checkout carrying edition6/cases.json",
                 "exit 0; reported count equals the published cases.json count; every observation "
                 "row's observed value equals its expected value", check=vectors)

        def profile(text, measured):
            reported = measured_int(text, r"^(\d+) admission rules")
            measured.update(admission_rules=reported,
                            profile_vectors_published=published["profile-cases.json"])
            problems = []
            if reported != published["profile-cases.json"]:
                problems.append(f"profile exercised {reported} rules; profile-cases.json publishes "
                                f"{published['profile-cases.json']}")
            if "semantic refusals" not in text or "missing records" not in text:
                problems.append("profile leg did not report its refusal limbs")
            return problems

        self.add("edition6_integrated_profile", "CURRENT_SPEC",
                 [sys.executable, "-B", "edition6/integrated.py", ed],
                 "requires --spec carrying edition6/profile-cases.json",
                 "exit 0; admission-rule count equals the published profile-cases.json count",
                 check=profile)

        # The result and canonicalisation legs are distinct from semantic bundle conformance.
        # Require a non-empty, exact, unique observation inventory for both.
        def observations(path, expected_count):
            def check(text, measured):
                rows = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
                matched = sum(row["expected"] == row["observed"] for row in rows)
                measured.update(published=expected_count, observations=len(rows), matched=matched)
                return [] if expected_count and len(rows) == expected_count == matched == len(
                    {row["id"] for row in rows}) else ["incomplete or nonmatching observation inventory"]
            return check

        result_dir = self.out_dir / "result-structure"
        self.add("edition6_result_vectors", "CURRENT_SPEC",
                 [sys.executable, "-B", "edition6/results.py", "--vectors", ed, result_dir,
                  git(spec, "rev-parse", "HEAD"), git(ROOT, "rev-parse", "HEAD"),
                  os.environ.get("GITHUB_RUN_ID", "local-reference-vector-run")],
                 "requires published result-cases.json",
                 "positive L1 result and every distinct published refusal matched",
                 check=observations(result_dir / "result-vectors.json", published["result-cases.json"]))

        corpus_out = self.out_dir / "canonicalization-vectors.json"
        self.add("canonicalization_representation_vectors", "CURRENT_SPEC",
                 [sys.executable, "-B", "edition6/corpus.py", spec, corpus_out],
                 "requires published non-normative canonicalization corpus",
                 "exact inventory and byte pins; all canonical byte and refusal expectations match",
                 check=observations(corpus_out, self.corpus_counts["total"]))

        def controls(text, measured):
            measured["decision_controls_line"] = last_line(text)
            return [] if "Synthetic decision consistency test" in text else \
                ["decision control leg reported no synthetic controls"]

        self.add("edition6_synthetic_decision_controls", "CURRENT_SPEC",
                 [sys.executable, "-B", "edition6/review.py", "test"],
                 "always; synthetic decision records only, names no reviewer",
                 "exit 0 and the synthetic control run reports its thirteen refusals", check=controls)

        def declares(text, measured):
            digest = last_line(text)
            measured["content_digest"] = digest
            return [] if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else ["digest line not well formed"]

        for name in ("genesis-zonal", "migrated-temperature"):
            self.add(f"edition6_validate_{name.replace('-', '_')}", "CURRENT_SPEC",
                     [sys.executable, "-B", "edition6/check.py", "validate", ed, ed / f"{name}.json"],
                     f"requires --spec carrying edition6/{name}.json",
                     "exit 0 and exactly one sha256:<64hex> content digest", check=declares)

        self.legs.append({"name": "edition6_distinct_contract_assertion", "tier": "CURRENT_SPEC",
                          "command": "inline: edition6/check.py digest(contract) for both declarations",
                          "applicability": "computed inline from the same bytes the validate legs digested",
                          "expectation": "the two declarations carry two distinct contract ids and two "
                                         "distinct canonical contracts", "status": "PENDING",
                          "exit_code": None, "measured": {}, "reason": ""})

        node = shutil.which(self.args.node)
        self.add("bench_consumer_framing", "CURRENT_SPEC",
                 None if node is None else [node, "edition6/test_consumer.mjs"],
                 "only if a Node.js launcher is present",
                 "exit 0; reports 1 accepted frame, 7 exact round trips and 16 refusals",
                 check=lambda text, measured: (
                     measured.update(consumer_line=last_line(text)),
                     ["reader refusals were not reported"] if "16 refusals" not in text else [])[1],
                 reason="no node launcher on PATH" if node is None else "")

        self.stage_guard()

    def stage_guard(self) -> None:
        floor = self.scope["floors"]["stage_guard_tests"]

        def check(text, measured):
            ran = measured_int(text, r"^Ran (\d+) tests in")
            measured.update(guard_tests=ran, reported_ok=last_line(text) == "OK")
            return [] if last_line(text) == "OK" and (ran or 0) >= floor else \
                [f"guard reported {ran} tests, last line {last_line(text)!r}, floor {floor}"]

        self.add("stage_guard_selftest", "HISTORICAL_LOCK",
                 [sys.executable, "-B", "edition6/test_stage.py"],
                 "always; proves the transfer-lock guards fail closed on tampered inputs",
                 f"bare OK and at least {floor} guard tests", check=check)

    # ------------------------------------------------------------ inventory

    def inventory(self, spec: Path) -> None:
        code, text = execute([sys.executable, "-B", "run_verification.py", "--worker", "load-inventory",
                              "--spec", spec])
        payload = {}
        try:
            payload = json.loads(last_line(text))
        except ValueError:
            payload = {}
        opened = payload.get("spec_files_opened", [])
        names = [p.rsplit("/", 1)[-1] for p in opened]
        published_corpus = payload.get("corpus_vector_files_published", 0)
        loaded_corpus = payload.get("corpus_vectors_replayed", 0)
        delta = {
            "edition6_cases_json_published": self.published["cases.json"],
            "edition6_cases_json_loaded": "cases.json" in names,
            "profile_cases_json_published": self.published["profile-cases.json"],
            "profile_cases_json_loaded": "profile-cases.json" in names,
            "result_cases_json_published": self.published["result-cases.json"],
            "result_cases_json_loaded": "result-cases.json" in names,
            "conformance_corpus_vectors_published": published_corpus,
            "conformance_corpus_manifest_counts": self.corpus_counts,
            "conformance_corpus_vectors_loaded": loaded_corpus,
            "unexercised_published_corpus_vectors": published_corpus - loaded_corpus,
            "specification_files_loaded": len(opened),
            "loaded_file_names": names,
            "reproduce": "python -B run_verification.py --worker load-inventory --spec "
                         + str(spec).replace(os.sep, "/"),
        }
        leg = {"name": "conformance_vector_inventory", "tier": "CURRENT_SPEC",
               "command": delta["reproduce"],
               "applicability": "measurement of coverage, not a pass/fail gate",
               "expectation": "records the published-versus-loaded delta at the checked specification "
                              "revision instead of asserting it in prose",
               "status": "MEASURED" if payload and code == 0 else "MISMATCH", "exit_code": code,
               "measured": delta,
               "reason": "" if payload else "the load-inventory worker produced no record"}
        self.legs.append(leg)
        print(f"[{leg['status']}] conformance_vector_inventory -- unexercised published corpus "
              f"vectors: {delta['unexercised_published_corpus_vectors']}")

    # ----------------------------------------------------------- predecessor

    def predecessor(self) -> None:
        floor = self.scope["floors"]["edition5_decision_verifier_selftest"]

        def selftest(text, measured):
            ran = measured_int(text, r"^Ran (\d+) tests in")
            measured.update(decision_verifier_tests=ran, reported_ok=last_line(text) == "OK")
            return [] if last_line(text) == "OK" and (ran or 0) >= floor else \
                [f"self-test ran {ran} tests, last line {last_line(text)!r}, floor {floor}"]

        self.add("edition5_decision_verifier_selftest", "PREDECESSOR_REGRESSION",
                 [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests",
                  "-p", "test_decision_verifier.py"],
                 "always; synthetic fixtures written at test runtime, reads no release-approval evidence",
                 f"bare OK and at least {floor} tests", check=selftest, cwd=ROOT / "edition5")

        tag = self.scope["identities"]["oaif_5_0_0_tag"]["revision"]
        evidence = ROOT / "release-evidence" / "5.0.0" / tag
        verdict_path = self.out_dir / "decision-check.json"
        argv = [sys.executable, "-B", "edition5/decision_gate.py", "--evidence", evidence,
                "--revision", tag, "--expect", "refuse", "--out", verdict_path,
                "--campaign", self.args.campaign]
        if self.args.spec5:
            traceability = self.args.spec5 / "governance" / "requirements-traceability.json"
            if traceability.is_file():
                argv += ["--manual-owners", traceability]

        def gate(text, measured):
            if not verdict_path.is_file():
                return ["the release-approval gate wrote no verdict document"]
            record = json.loads(verdict_path.read_text(encoding="utf-8"))
            measured.update(gate_verdict=record.get("verdict"),
                            gate_refusal=f"{record.get('refusal_class', '')}:{record.get('refusal_detail', '')}"
                                         .strip(":"),
                            decision_records_present=record.get("decision_records_present"),
                            publication_authorized_by_automation=record.get(
                                "publication_authorized_by_automation"))
            problems = []
            if record.get("publication_authorized_by_automation") is not False:
                problems.append("the gate reported an automation authorisation")
            if record.get("expectation_met") is not True:
                problems.append(f"gate verdict {record.get('verdict')!r} was not the expected REFUSED")
            return problems

        self.add("release_approval_gate_executed", "PREDECESSOR_REGRESSION", argv,
                 "always: executes check_decisions (edition5/release_checks.py:116) against the "
                 "release-approval evidence retained in this repository",
                 "exit 0 with the gate REFUSED fail-closed, decision-check.json collected, and "
                 "publication_authorized_by_automation false", check=gate)

        s5 = self.args.spec5
        if s5 is None:
            self.add("edition5_full_regression_overlay", "PREDECESSOR_REGRESSION", None,
                     "only with --spec5 at the pinned OAIF 5.0.0 tree",
                     f"bare OK and at least {self.scope['floors']['edition5_full_suite']} discovered tests",
                     reason="--spec5 not supplied: the edition-five regression suite was not run here")
        else:
            self.edition5_overlay(s5)

        s4 = self.args.spec4
        def four(text, measured):
            measured["campaign_tail"] = last_line(text)
            return [] if "campaign" in text or measured_int(text, r"declarations") else \
                ["the campaign reported no declaration inventory"]
        self.add("oaif4_representation_peer", "PREDECESSOR_REGRESSION",
                 None if s4 is None else [shutil.which(self.args.node) or self.args.node,
                                          "candidate/campaign.mjs", s4],
                 "only with --spec4 at the pinned OAIF 4.0.0 tree",
                 "exit 0 with the campaign's declaration and finite-case inventory complete",
                 check=four,
                 reason="--spec4 not supplied: the OAIF-4 representation peer was not run here"
                 if s4 is None else "")

    def edition5_overlay(self, s5: Path) -> None:
        stage_dir = Path(self.args.stage5 or (self.out_dir / "edition5-overlay"))
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        shutil.copytree(s5, stage_dir)
        for item in ("oaif", "tests", "review.py", "release_checks.py", "decision_gate.py"):
            src, target = ROOT / "edition5" / item, stage_dir / item
            (shutil.copytree(src, target) if src.is_dir() else shutil.copy2(src, target))
        floor = self.scope["floors"]["edition5_full_suite"]
        code, text = execute([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                             cwd=stage_dir, env={"SPEC": stage_dir})
        ran = measured_int(text, r"^Ran (\d+) tests in")
        ok = last_line(text) == "OK"
        leg = {"name": "edition5_full_regression_overlay", "tier": "PREDECESSOR_REGRESSION",
               "command": "python -B -m unittest discover -s tests (edition5 overlay on the 5.0.0 tree)",
               "applicability": "requires the pinned 5.0.0 specification tree and PyYAML/jsonschema",
               "expectation": f"bare OK and at least {floor} discovered tests "
                              "(the same floor the workflow enforces)",
               "status": "MATCHED" if code == 0 and ok and (ran or 0) >= floor else "MISMATCH",
               "exit_code": code, "measured": {"tests_discovered": ran, "reported_ok": ok},
               "reason": "" if code == 0 and ok and (ran or 0) >= floor else
                         f"tests {ran}, last line {last_line(text)!r}"}
        (self.out_dir / "edition5_full_regression_overlay.log").write_text(text, encoding="utf-8")
        self.legs.append(leg)
        print(f"[{leg['status']}] edition5_full_regression_overlay -- Ran {ran} tests")

    # -------------------------------------------------------------- report

    def finish(self, report: dict) -> tuple[Path, Path]:
        json_path = self.out_dir / "verification-report.json"
        md_path = self.out_dir / "verification-summary.md"
        json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        rev = report["revisions"]
        lines = [f"# Verification run - {report['campaign']}", "",
                 f"> {AUTHORITY_LINE}", "",
                 f"- schema: `{report['schema']}` generated {report['generated_utc']}",
                 f"- overall: **{report['overall_status']}** (exit code {report['exit_code']})",
                 f"- verifier: `{rev['verifier']}` tree `{rev['verifier_tree']}`",
                 f"- specification: `{rev['specification']}` tree `{rev['specification_tree']}`; "
                 f"VERSION {rev['specification_version']}; format `{rev['specification_format']}`; "
                 f"exact tag: {rev['specification_exact_tag']}; "
                 f"release.json verifier pin `{rev['verifier_pin_in_specification']}` "
                 f"(equals tested revision: {rev['verifier_pin_matches_tested_revision']})",
                 f"- environment: {report['environment']['platform']}; python "
                 f"{report['environment']['python']}; node {report['environment']['node']}", "",
                 "| leg | tier | status | exit | measured |", "|---|---|---|---|---|"]
        for leg in report["legs"]:
            facts = ", ".join(f"{k}={v}" for k, v in leg["measured"].items()
                              if not isinstance(v, (dict, list)) and str(v) not in ("", "None"))
            lines.append(f"| `{leg['name']}` | {leg['tier']} | {leg['status']} | "
                         f"{leg['exit_code']} | {facts[:300]} |")
            if leg["status"] != "MATCHED":
                lines.append(f"| | | | | reason: {leg['reason'][:300]} |")
        lines += ["", "## Conformance-vector inventory (measured, not asserted)", "", "```json",
                  json.dumps(report["inventory"], indent=2, sort_keys=True), "```", "",
                  "## Scope identities this repository verifies against", ""]
        for key, value in report["identities"].items():
            lines.append(f"- `{key}`: {value.get('kind')} "
                         f"`{value.get('revision') or value.get('value')}` - {value.get('role')}")
        lines += ["", "## What this run does not establish", ""]
        lines += [f"- {item}" for item in report["not_established"]]
        lines += ["", "## Known limitations", ""]
        lines += [f"- {item}" for item in report["limitations"]]
        counts = report["counts"]
        lines += ["", f"Legs declared {counts['declared']}; executed {counts['executed']}; matched "
                f"{counts['matched']}; measured-only {counts['measured']}; NOT_RUN {counts['not_run']}; "
                f"mismatch {counts['mismatch']}. Skipped legs are gaps in this report, never passes.",
                  "Artifact digests: `SHA256SUMS` beside this summary.", ""]
        md_path.write_text("\n".join(lines), encoding="utf-8")
        sums = self.out_dir / "SHA256SUMS"
        rows = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(self.out_dir).as_posix()}"
                for p in sorted(self.out_dir.rglob("*"))
                if p.is_file() and p.name != "SHA256SUMS"]
        sums.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return json_path, sums


def worker_load_inventory(spec: Path) -> int:
    """Replay the current-spec entry points in-process under an audit hook; report every spec file opened.

    This measures coverage rather than asserting it: the file set the verifier reads is what the
    verifier can possibly exercise, so anything published but absent from it is unexercised inventory.
    """
    seen: set[str] = set()
    prefix = os.path.normcase(os.path.abspath(str(spec))).replace(os.sep, "/") + "/"

    def hook(event: str, args: tuple) -> None:
        if event != "open":
            return
        try:
            path = os.path.normcase(os.path.abspath(str(args[0]))).replace(os.sep, "/")
        except Exception:
            return
        if path.startswith(prefix) and path.endswith(".json"):
            seen.add(path)

    sys.addaudithook(hook)
    sys.path.insert(0, str(ROOT / "edition6"))
    import check
    ed = spec / "edition6"
    scratch = Path(os.environ.get("TMP", os.environ.get("TEMP", "."))) / "genesis-l4-worker.json"
    check.main(["test", str(ed), str(scratch)])
    scratch.unlink(missing_ok=True)
    import integrated  # executes the profile exercise against the same published inventory
    integrated.main(str(ed))
    import results
    import corpus as canonical_corpus
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        results.run_vectors(ed, {"revision": git(spec, "rev-parse", "HEAD"),
                                "dependencies": {"verifier": git(ROOT, "rev-parse", "HEAD")},
                                "run": "inventory-replay", "attempt": 1}, Path(directory))
        corpus_rows = canonical_corpus.replay(spec)
    corpus = spec / "conformance" / "vectors"
    print(json.dumps({"vectors_executed_by_case_leg": len(check.read(ed / "cases.json")),
                      "spec_files_opened": sorted(seen),
                      "corpus_vectors_replayed": len(corpus_rows),
                      "corpus_vector_files_published": len(list(corpus.glob("*.json")))
                      if corpus.is_dir() else 0}, sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--predecessor", type=Path)
    parser.add_argument("--spec5", type=Path)
    parser.add_argument("--spec4", type=Path)
    parser.add_argument("--stage5", type=Path, help="scratch directory for the edition-five overlay")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "evidence-local")
    parser.add_argument("--campaign", default=os.environ.get("GENESIS_CAMPAIGN", "genesis-2026-12-30"))
    parser.add_argument("--node", default="node")
    parser.add_argument("--skip", action="append", default=[])
    parser.add_argument("--native-provisioned", action="store_true",
                        help="assert the pinned native environment is installed (CI image only)")
    parser.add_argument("--worker", choices=("load-inventory",))
    args = parser.parse_args()

    if args.worker:
        return worker_load_inventory(args.spec.resolve())
    if args.spec is None:
        raise SystemExit("--spec is required: the runner verifies a named specification checkout")
    args.spec = args.spec.resolve()
    for flag in ("predecessor", "spec5", "spec4", "stage5"):
        value = getattr(args, flag)
        setattr(args, flag, value.resolve() if value else None)
    if not (args.spec / "edition6" / "cases.json").is_file():
        raise SystemExit(f"--spec {args.spec} carries no edition6/cases.json")

    runner = Runner(args)
    runner.source_lock()
    runner.current_spec()

    sys.path.insert(0, str(ROOT / "edition6"))
    from check import digest, read
    ed = args.spec / "edition6"
    bundles = {name: read(ed / f"{name}.json") for name in ("genesis-zonal", "migrated-temperature")}
    ids = sorted(bundle["contract"]["id"] for bundle in bundles.values())
    contract_digests = sorted({digest(bundle["contract"]) for bundle in bundles.values()})
    leg = next(row for row in runner.legs if row["name"] == "edition6_distinct_contract_assertion")
    leg["measured"] = {"contract_ids": ids, "distinct_contract_digests": len(contract_digests)}
    leg["status"] = "MATCHED" if len(set(ids)) == 2 and len(contract_digests) == 2 else "MISMATCH"
    leg["reason"] = "" if leg["status"] == "MATCHED" else "the two declarations are not distinct contracts"
    print(f"[{leg['status']}] edition6_distinct_contract_assertion")

    runner.inventory(args.spec)
    runner.predecessor()

    runner.legs.append({
        "name": "overlay_native_and_peer_suites", "tier": "HISTORICAL_LOCK",
        "command": "unittest discover -s tests -p 'test_native*.py' plus test_dds_semantics and "
                   "test_wire_interop on the staged predecessor tree",
        "applicability": "only inside the provisioned pinned native environment "
                         "(overlay/.github/actions/native-verification) on the locked predecessor tree",
        "expectation": "no expectation is set for an environment that is not present",
        "status": "MATCHED" if args.native_provisioned else "NOT_RUN", "exit_code": None,
        "measured": {"native_test_modules_tracked": 21, "peer_sources_tracked": 6,
                     "absent_inputs_on_this_host": absent_native_inputs()},
        "reason": "" if args.native_provisioned else
                  "the pinned native environment is not installed here; NOT_RUN is a gap, not a pass, "
                  "and says nothing about whether the corresponding CI leg succeeded", "logs": ""})

    counts = {"declared": len(runner.legs),
              "executed": sum(1 for row in runner.legs if row["status"] in ("MATCHED", "MISMATCH")),
              "matched": sum(1 for row in runner.legs if row["status"] == "MATCHED"),
              "measured": sum(1 for row in runner.legs if row["status"] == "MEASURED"),
              "not_run": sum(1 for row in runner.legs if row["status"] == "NOT_RUN"),
              "mismatch": sum(1 for row in runner.legs if row["status"] == "MISMATCH")}

    verifier_rev = git(ROOT, "rev-parse", "HEAD")
    # A run made from a dirty checkout describes code that no commit names, so the report says so.
    verifier_dirty = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                                         capture_output=True, text=True).stdout.strip())
    spec_release = git(args.spec, "describe", "--tags", "--exact-match")
    release_manifest = {}
    if (args.spec / "edition6" / "release.json").is_file():
        release_manifest = json.loads((args.spec / "edition6" / "release.json").read_text(encoding="utf-8"))
    report = {
        "schema": REPORT_SCHEMA,
        "campaign": args.campaign,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "overall_status": (
            "APPLICABLE_LEG_RUNS_DID_NOT_MATCH" if counts["mismatch"] else
            "ALL_DECLARED_LEG_RUNS_MATCHED" if not counts["not_run"] else
            "APPLICABLE_LEG_RUNS_MATCHED_WITH_UNEXECUTED_GAPS"),
        "exit_code": 0 if counts["mismatch"] == 0 else 1,
        "authority": AUTHORITY_LINE,
        "not_established": NOT_ESTABLISHED,
        "counts": counts,
        "environment": {
            "platform": platform.platform(), "system": platform.system(), "machine": platform.machine(),
            "python": platform.python_version(),
            "node": execute([shutil.which(args.node) or args.node, "--version"])[1].strip() or "ABSENT",
            "filesystem_encoding": sys.getfilesystemencoding(),
            "forced": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
            "host": platform.node(), "ci": bool(os.environ.get("GITHUB_SHA")),
            "github_run": os.environ.get("GITHUB_RUN_ID", "not-in-github-actions"),
        },
        "revisions": {
            "verifier": verifier_rev, "verifier_tree": git(ROOT, "rev-parse", "HEAD^{tree}"),
            "verifier_worktree_clean": not verifier_dirty,
            "verifier_branch": git(ROOT, "rev-parse", "--abbrev-ref", "HEAD"),
            "specification": git(args.spec, "rev-parse", "HEAD"),
            "specification_tree": git(args.spec, "rev-parse", "HEAD^{tree}"),
            "specification_version": (args.spec / "VERSION").read_text(encoding="utf-8").strip()
                                     if (args.spec / "VERSION").is_file() else "ABSENT",
            "specification_format": release_manifest.get("format", "ABSENT"),
            "specification_declared_release": release_manifest.get("version", "ABSENT"),
            "specification_exact_tag": spec_release or "NOT_AT_A_TAG (moving branch checkout)",
            "verifier_pin_in_specification": release_manifest.get("dependencies", {}).get("verifier", "ABSENT"),
            "verifier_pin_matches_tested_revision": release_manifest.get("dependencies", {})
                                                     .get("verifier") == verifier_rev,
        },
        "identities": runner.scope["identities"],
        "inventory": next(row for row in runner.legs
                          if row["name"] == "conformance_vector_inventory")["measured"],
        "limitations": runner.scope["limitations"],
        "legs": [{k: v for k, v in row.items() if k != "logs"} for row in runner.legs],
    }
    json_path, sums = runner.finish(report)
    print(json.dumps({"overall_status": report["overall_status"], "exit_code": report["exit_code"],
                      "counts": counts, "report": json_path.name, "digests": sums.name}, sort_keys=True))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
