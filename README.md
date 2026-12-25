# OAIF verification

Private companion repository for the native and peer reference verification work associated with the public OAIF contract specification. This repository does not define the OAIF grammar, normative interface semantics, or a release version. It is not an independent implementation and is not production or hardware qualification.

## Source and execution

`source-lock.json` pins the exact OAIF source revision and tree, every transferred file by Git blob and SHA-256, and the historical scope and qualification limitation of all 50 native reference profiles. `overlay/` preserves those exact source bytes. The OAIF repository remains the authority for contract definitions and portable conformance checks.

The workflow checks out the identified OAIF revision in a disposable directory, verifies the source lock, verifies the contract freeze, stages the reference verification inputs without overwriting conflicting bytes, provisions its pinned native environment, and executes the native and peer suites. The initial workflow only verifies the pinned predecessor; it does not qualify a later OAIF revision. Future candidate runs must identify an exact contract revision and establish matching evidence before that revision can claim an outcome. No actual hosted result is claimed by this README.

## Scope and operation

- OAIF contract development, normative schemas and portable conformance stay in OAIF.
- The native implementation and tests here are synthetic, local reference exercises. A native host binding or local loopback is not proof of device behavior or independent interoperability.
- Do not use proprietary SDKs, standards text or other third-party material without the applicable rights. The source and notices are carried from the pinned predecessor; this is not a rights-clearance record.
- A successful reference campaign must record the exact revision actually executed, resolved dependencies, individual outcomes and limitations. Results from another revision do not qualify a new one.
- Do not copy generated SDK outputs, build objects, environment caches or production data into this repository.
