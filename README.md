# OAIF verification

Companion repository for the native and peer reference verification work associated with the public OAIF contract specification. This repository does not define the OAIF grammar, normative interface semantics, or a release version. It is not an independent implementation and is not production or hardware qualification.

## Source and execution

`source-lock.json` pins the exact OAIF source revision and tree, every transferred file by Git blob and SHA-256, and the historical scope and qualification limitation of all 50 native reference profiles. `overlay/` preserves those exact source bytes. The OAIF repository remains the authority for contract definitions and portable conformance checks.

The workflow checks out the identified OAIF revision in a disposable directory, verifies the source lock, verifies the contract freeze, stages the reference verification inputs without overwriting conflicting bytes, provisions its pinned native environment, and executes the native and peer suites. The historical job verifies only the locked predecessor. A second job checks the exact released OAIF revision pinned in `.github/workflows/reference-verification.yml`. It first exercises an externally authored temperature boundary fixture, then replays the full release's 27 declarations and 918 finite cases through generated ECMAScript representation code. The peer checks the declaration digest, all interaction roles and their declared types, exact inventory, duplicate/missing/wrong-digest refusal controls and canonical accepted-value digests. A third job runs the edition-five checker in `edition5/`: it overlays that directory's package, `review.py` and its 18 regression modules onto the pinned OAIF 5.0.0 release tree, which carries no checker of its own, and refuses any run that reports fewer than 249 discovered tests or any failure. Every job reports its exact execution scope at its own revision; none qualifies another revision or grants independent, hardware, runtime, or production qualification. No hosted result is claimed by this README.

The locked predecessor job also runs `edition5/tests/test_decision_verifier.py` before any native provisioning, and collects its log as the `OAIF-5-decision-record-selftest` artifact. That suite exercises the per-work-package release-approval record verifier `check_decisions` against synthetic `decisions.json` and `WPnn.md` fixtures written into a temporary directory at test runtime: it asserts the accepted shape, one refusal per enforced limb, and that each refusal disappears when only that defect is removed. The leg reads no release-approval evidence, names no reviewer, and stays green or red on the verifier's own logic. Enabling the `final` review mode over real evidence remains a separate owner decision, and the verifier reports `publication_authorized_by_automation: false` on every path, including a full pass.

## Scope and operation

- OAIF contract development, normative schemas and portable conformance stay in OAIF.
- The native implementation and tests here are synthetic, local reference exercises. A native host binding or local loopback is not proof of device behavior or independent interoperability.
- Do not use proprietary SDKs, standards text or other third-party material without the applicable rights. The source and notices are carried from the pinned predecessor; this is not a rights-clearance record.
- A successful reference campaign must record the exact revision actually executed, resolved dependencies, individual outcomes and limitations. Results from another revision do not qualify a new one.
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
