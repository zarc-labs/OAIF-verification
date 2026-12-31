# OAIF verification

Companion repository for the native and peer reference verification work associated with the public OAIF contract specification. This repository does not define the OAIF grammar, normative interface semantics, or a release version. It is not an independent implementation and is not production or hardware qualification.

## Source and execution

`source-lock.json` pins the exact OAIF source revision and tree, every transferred file by Git blob and SHA-256, and the historical scope and qualification limitation of all 50 native reference profiles. `overlay/` preserves those exact source bytes. The OAIF repository remains the authority for contract definitions and portable conformance checks.

The workflow checks out the identified OAIF revision in a disposable directory, verifies the source lock, verifies the contract freeze, stages the reference verification inputs without overwriting conflicting bytes, provisions its pinned native environment, and executes the native and peer suites. The historical job verifies only the locked predecessor. A second job checks the exact released OAIF revision pinned in `.github/workflows/reference-verification.yml`. It first exercises an externally authored temperature boundary fixture, then replays the full release's 27 declarations and 918 finite cases through generated ECMAScript representation code. The peer checks the declaration digest, all interaction roles and their declared types, exact inventory, duplicate/missing/wrong-digest refusal controls and canonical accepted-value digests. A third job runs the edition-five checker in `edition5/`: it overlays that directory's package, `review.py` and its 18 regression modules onto the pinned OAIF 5.0.0 release tree, which carries no checker of its own, and refuses any run that reports fewer than 249 discovered tests or any failure. Every job reports its exact execution scope at its own revision; none qualifies another revision or grants independent, hardware, runtime, or production qualification. No hosted result is claimed by this README.

The locked predecessor job also runs `edition5/tests/test_decision_verifier.py` before any native provisioning, and collects its log as the `OAIF-5-decision-record-selftest` artifact. That suite exercises the per-work-package release-approval record verifier `check_decisions` against synthetic `decisions.json` and `WPnn.md` fixtures written into a temporary directory at test runtime: it asserts the accepted shape, one refusal per enforced limb, and that each refusal disappears when only that defect is removed. The leg reads no release-approval evidence, names no reviewer, and stays green or red on the verifier's own logic. Enabling the `final` review mode over real evidence remains a separate owner decision, and the verifier reports `publication_authorized_by_automation: false` on every path, including a full pass.

Separately from that self-test, the `edition-five` job now executes the gate itself through `edition5/decision_gate.py` and collects `evidence/decision-check.json`. The gate runs `check_decisions` (`edition5/release_checks.py:116`) against the release-approval evidence retained in this repository at `release-evidence/5.0.0/f449a24253748631d7f4e4328a13a9897238bc16/`, with the manual-owner map derived from that specification revision's own `governance/requirements-traceability.json`. That retained directory carries `candidate.json`, `verification.log`, `SHA256SUMS` and a README but no `decisions.json` and no `WPnn.md` records, so the correct and expected outcome is a fail-closed refusal, and the step's expectation is `verdict == REFUSED`. Nothing was weakened to make it green: the gate's required record set, its refusal limbs and its hard `publication_authorized_by_automation: false` are unchanged, and an unexpected acceptance turns the step red. Before this, `check_decisions` was reachable in production only from `edition5/review.py:228` behind `REVIEW_MODE=final`, no CI path executed that call site, and no step produced or collected a decision-check document.

## Verification scope and exact identities

`verification-scope.json` is the authoritative declaration of which OAIF identity each leg verifies, and `run_verification.py` re-measures it instead of trusting the document. The three identities that are easy to blur are genuinely different things, measured on 2026-12-31:

| identity | exact revision | what it is | CI status |
|---|---|---|---|
| release `6.0.1` | tag `v6.0.1` = `1114e5a2ac7ad6d445b9a4d613cb460302673de8` (tree `3c70f235a3617d806c984a02a33bc3e7785580a7`) | the published sixth-edition release; 219 vectors in `edition6/cases.json`, 35 corpus vectors | checked out by `edition-six-release` at the exact commit; outcome requires hosted execution |
| format `oaif/6.0.0` | identifier, not a commit | the bundle format every declaration carries; `edition6/check.py` asserts this string and never a release version | asserted by `edition6/candidate.py:24` and the workflow's identity step |
| branch `main` | `1a04f4a1c65047a312e090398404244fdf13baf9` at measurement | what `edition-six-main` actually verifies today; 219 vectors, 37 corpus vectors | checked out as `refs/heads/main`, a moving ref |

`git rev-list --left-right --count origin/main...v6.0.1` measures `33 0`: main is 33 commits ahead of the
release tag and its conformance corpus differs from the release by two canonicalisation vectors. So the
`edition-six-main` job is a **main-integration** result and is labelled as one; it is not a verification of
release 6.0.1, and no document in this repository may say otherwise. Retained runs for both identities live
in `verification-runs/`. The specification's own `edition6/release.json` also pins a verifier revision
(`dependencies.verifier`); the runner records that pin and whether it equals the revision actually executed.
The new exact-release job does not assert that pin matches; approval and publication remain separate.

## Conformance-vector inventory

`run_verification.py` measures the inventory by replaying the current-spec legs and their observation rows under a Python audit hook
(`python -B run_verification.py --worker load-inventory --spec <OAIF-6.0.1-checkout>`) and reporting every
specification file the verifier actually opens, so the delta is a computed number rather than a claim:

| inventory | published at `v6.0.1` | published at `main` | loaded by this verifier |
|---|---|---|---|
| `edition6/cases.json` semantic vectors | 219 | 219 | yes, all 219, one observation row each |
| `edition6/profile-cases.json` admission vectors | 75 | 75 | yes, all 75 |
| `edition6/result-cases.json` result vectors | 8 | 8 | runner checks positive L1 and all published rejection vectors; results recorded per execution |
| `conformance/vectors/*.json` canonicalisation corpus | 35 (22 accept / 13 refuse) | 37 (23 accept / 14 refuse) | runner checks exact vector inventory, pinned bytes, canonical bytes and rejection reasons; representation only |

Historical retained runs reported a corpus coverage gap. New executions have a separate representation
leg that requires the complete inventory and preserves the corpus disclaimer: matching byte-identical
canonical JSON is not qualification, independent interoperability, or formal publication authority.

## Layout: current conformance against predecessor regression

- `edition6/` is the current sixth-edition verifier. Only a `CURRENT_SPEC` leg may be described as conformance with edition 6.
- `edition5/` and `candidate/` are predecessor regression exercises against the 5.0.0 and 4.0.0 trees. A green run there is proof of non-regression of older editions, nothing more.
- `overlay/` and `stage.py` verify the frozen historical transfer at the `source-lock.json` revision, whose 50 native profiles are recorded `EXECUTABLE_SLICE` / `NOT_ASSESSED_BY_REFERENCE_TOOL`.
- `archive/` holds frozen campaign evidence, retained as history and never rewritten or deleted.
- `verification-runs/` holds retained machine-readable runs; its README states the same tier rule.

## Scope and operation

- OAIF contract development, normative schemas and portable conformance stay in OAIF.
- The native implementation and tests here are synthetic, local reference exercises. A native host binding or local loopback is not proof of device behavior or independent interoperability.
- Do not use proprietary SDKs, standards text or other third-party material without the applicable rights. The source and notices are carried from the pinned predecessor; this is not a rights-clearance record.
- A successful reference campaign must record the exact revision actually executed, resolved dependencies, individual outcomes and limitations. Results from another revision do not qualify a new one.
- Platform and language limits, measured rather than assumed: the native and peer suites under `overlay/` need the pinned Linux toolchain from `overlay/.github/actions/native-verification` (build-essential, libhdf5, OpenMPI), the pinned Python peers (`scapy==2.8.0`, `msgspec`, the up-protocol stack) and, for the accelerator slices, vendor CUDA or ROCm headers; on a host without them those legs are `NOT_RUN` and are never reported as passed. The JavaScript legs need a Node launcher (CI pins 22.23.5). The OAIF 4.0.0 representation peer is POSIX-only: `candidate/campaign.mjs` compares the dialect-4 CLI's stdout byte-for-byte, and CPython on Windows terminates pipe writes with CRLF, so the same inputs differ by one `\r` per document. The edition-six and edition-five legs carry no such dependency and were measured green on Windows/CPython 3.14.
- An internally maintained reference verifier is not proof of independent interoperability. Every leg here is the same estate checking its own reading of its own specification; there is no second, unaffiliated implementation anywhere in this repository's evidence.
- Do not copy generated SDK outputs, build objects, environment caches or production data into this repository.

## OAIF 6 main integration

The active demonstration edition is the OAIF edition-6 specification candidate on OAIF `main`. Its release version is read from `edition6/release.json` rather than repeated here, and the workflow requires `VERSION`, `version` and `proposedTag` to agree and to sit in the minor band that `format` declares. The `edition-six-main` job in the existing reference-verification workflow checks the current OAIF main tree with the verifier revision actually checked out by GitHub. It records both exact commit and tree identities, the declaration's verifier pin and whether that pin matches the tested revision, and the unchanged publication decisions. It runs the edition-six admission vectors, integrated profile and synthetic decision refusal controls, exercises the bench notification reader framing refusals in `edition6/test_consumer.mjs`, then validates the Genesis zonal declaration and migrated temperature declaration and requires the two to carry distinct contract identities. The retained edition-four and predecessor jobs are historical regression exercises, not a second demonstration authority.

This cross-main integration job is separate from the specification repository's exact-pinned candidate review. Its evidence is not an independent implementation, publication approval, deployment or device qualification. If the two verifier identities differ, the artifact explicitly records that distinction; the result never substitutes for the exact release pin.

## Local candidate evaluation

Use two source checkouts and an isolated Python environment. For a reproduction of
a retained integration result, select the exact specification and verifier revisions
recorded in its `identity.json` artifact; for an exact-pinned candidate review,
select the verifier named by the specification's `edition6/release.json`. Do not
substitute moving main branches for those recorded identities.

The following POSIX-shell example runs the semantic subset of the
`edition-six-main` job. Start in the verifier checkout, with a matching OAIF
checkout alongside it at `../OAIF`, and use the workflow's Python version.

```sh
git rev-parse HEAD
git -C ../OAIF rev-parse HEAD
python -m venv .venv-evaluation
. .venv-evaluation/bin/activate
python -m pip install -r edition6/requirements.txt
python -m pip check
mkdir -p evidence
python edition6/check.py test ../OAIF/edition6 evidence/vectors.json
python edition6/integrated.py ../OAIF/edition6
python edition6/check.py validate ../OAIF/edition6 ../OAIF/edition6/genesis-zonal.json
python edition6/check.py validate ../OAIF/edition6 ../OAIF/edition6/migrated-temperature.json
```

Retain the two printed revisions, resolved Python dependency versions, command
exit outcomes and `evidence/vectors.json` outside tracked source. An evaluator
should expect the checker to report every vector outcome and its comparison checks,
the profile exercise to report its coverage, and each validated declaration to
produce a digest. A failed or unexecuted command is not evidence of success; the
reference workflow performs additional checks and records its own identity.
Use its exact-revision artifacts for the full integration evidence, including
the explicit verifier-pin match or mismatch. This example does not exercise native
ECU behavior or establish publication, independent interoperability, runtime
qualification or product acceptance.

## Deterministic execution

`run_verification.py` is the single deterministic entry point for a local reproduction. It reads
`verification-scope.json`, forces UTF-8 and `-B` for every child, runs each applicable leg as its own
subprocess, and writes `verification-report.json`, `verification-summary.md`, `decision-check.json`,
`vectors.json` and `SHA256SUMS` into `--out-dir`:

```sh
python -B run_verification.py --spec /path/to/OAIF-6.0.1 \
  --predecessor /path/to/OAIF-at-375c3186 --spec5 /path/to/OAIF-5.0.0 \
  --out-dir /path/to/outside-the-repo --campaign genesis-2026-12-30
```

Each leg declares its applicability, its expectation and the numbers it measured. Expectations are exact
counts taken from the published inventory (219 vectors, 75 admission rules), a documented floor (25
decision-verifier tests, 249 discovered edition-five tests), or a fail-closed verdict (`REFUSED` for the
release-approval gate over the retained evidence, which carries no decision records). A leg whose count
does not match its published inventory turns the run red; a leg that could not run is `NOT_RUN` with the
missing input named, and the overall status then reads `APPLICABLE_LEG_RUNS_MATCHED_WITH_UNEXECUTED_GAPS`.
Retained runs live in `verification-runs/`, which also states the tier rule that keeps a predecessor
regression from being read as current conformance.
