# OAIF verification

Companion repository for the native and peer reference verification work associated with the public OAIF contract specification. This repository does not define the OAIF grammar, normative interface semantics, or a release version. It is not an independent implementation and is not production or hardware qualification.

## Source and execution

`source-lock.json` pins the exact OAIF source revision and tree, every transferred file by Git blob and SHA-256, and the historical scope and qualification limitation of all 50 native reference profiles. `overlay/` preserves those exact source bytes. The OAIF repository remains the authority for contract definitions and portable conformance checks.

The workflow checks out the identified OAIF revision in a disposable directory, verifies the source lock, verifies the contract freeze, stages the reference verification inputs without overwriting conflicting bytes, provisions its pinned native environment, and executes the native and peer suites. The historical job verifies only the locked predecessor. A second job checks the exact released OAIF revision pinned in `.github/workflows/reference-verification.yml`. It first exercises an externally authored temperature boundary fixture, then replays the full release's 27 declarations and 918 finite cases through generated ECMAScript representation code. The peer checks the declaration digest, all interaction roles and their declared types, exact inventory, duplicate/missing/wrong-digest refusal controls and canonical accepted-value digests. A third job runs the edition-five checker in `edition5/`: it overlays that directory's package, `review.py` and its 17 regression modules onto the pinned OAIF 5.0.0 release tree, which carries no checker of its own, and refuses any run that reports fewer than 249 discovered tests or any failure. Every job reports its exact execution scope at its own revision; none qualifies another revision or grants independent, hardware, runtime, or production qualification. No hosted result is claimed by this README.

## Scope and operation

- OAIF contract development, normative schemas and portable conformance stay in OAIF.
- The native implementation and tests here are synthetic, local reference exercises. A native host binding or local loopback is not proof of device behavior or independent interoperability.
- Do not use proprietary SDKs, standards text or other third-party material without the applicable rights. The source and notices are carried from the pinned predecessor; this is not a rights-clearance record.
- A successful reference campaign must record the exact revision actually executed, resolved dependencies, individual outcomes and limitations. Results from another revision do not qualify a new one.
- Do not copy generated SDK outputs, build objects, environment caches or production data into this repository.

## OAIF 6 main integration

The active demonstration edition is the OAIF edition-6 specification candidate on OAIF `main`. Its release version is read from `edition6/release.json` rather than repeated here, and the workflow requires `VERSION`, `version` and `proposedTag` to agree and to sit in the minor band that `format` declares. The `edition-six-main` job in the existing reference-verification workflow checks the current OAIF main tree with the verifier revision actually checked out by GitHub. It records both exact commit and tree identities, the declaration's verifier pin and whether that pin matches the tested revision, and the unchanged publication decisions. It runs the edition-six admission vectors, integrated profile and synthetic decision refusal controls, exercises the bench notification reader framing refusals in `edition6/test_consumer.mjs`, then validates the Genesis zonal declaration and migrated temperature declaration and requires the two to carry distinct contract identities. The retained edition-four and predecessor jobs are historical regression exercises, not a second demonstration authority.

This cross-main integration job is separate from the specification repository's exact-pinned candidate review. Its evidence is not an independent implementation, publication approval, deployment or device qualification. If the two verifier identities differ, the artifact explicitly records that distinction; the result never substitutes for the exact release pin.
