# Verification run - genesis-2026-12-30

> Internal engineering reference verification performed by the verifier's own maintained code. NOT an independent implementation, NOT third-party interoperability proof, NOT hardware, runtime or production qualification, NOT a publication authorisation.

- schema: `zarc.oaif-verification.run-report/1` generated 2026-12-30T23:10:58Z
- overall: **APPLICABLE_LEG_RUNS_MATCHED_WITH_UNEXECUTED_GAPS** (exit code 0)
- verifier: `57d9a5b7ed79c84a6f92f178fbe8c1d0b9369efb` tree `bf3de0606d6492fe4963d1f23a67f16098b61317`
- specification: `1a04f4a1c65047a312e090398404244fdf13baf9` tree `a8fb4e5dffb371ffc4b8fc8c1b20b7f2d308d571`; VERSION 6.0.1; format `oaif/6.0.0`; exact tag: NOT_AT_A_TAG (moving branch checkout); release.json verifier pin `e46f7f6dbc4040c0819d9e005172fd458fe095f4` (equals tested revision: False)
- environment: Windows-11-10.0.26300-SP0; python 3.14.10; node v26.13.0

| leg | tier | status | exit | measured |
|---|---|---|---|---|
| `source_lock_manifest` | HISTORICAL_LOCK | MATCHED | 0 | stage_status=SOURCE_LOCK_VERIFIED, files=48, native_profiles=50, origin_revision=375c31866d393bcd2ff56307db25efa4daa2400f |
| `source_lock_transfer` | HISTORICAL_LOCK | MATCHED | 0 | stage_status=SOURCE_LOCK_VERIFIED, files=48, native_profiles=50, origin_revision=375c31866d393bcd2ff56307db25efa4daa2400f |
| `edition6_semantic_vectors` | CURRENT_SPEC | MATCHED | 0 | vectors_reported=219, vectors_published_in_cases_json=219, observation_rows=219, observation_rows_matching=219 |
| `edition6_integrated_profile` | CURRENT_SPEC | MATCHED | 0 | admission_rules=75, profile_vectors_published=75 |
| `edition6_synthetic_decision_controls` | CURRENT_SPEC | MATCHED | 0 | decision_controls_line=Synthetic decision consistency test and thirteen refusals passed |
| `edition6_validate_genesis_zonal` | CURRENT_SPEC | MATCHED | 0 | content_digest=sha256:fb85bfa38c8f057d6b95a34e4d83c5c5fce51e6b0a73412a3dd1698e45f298b6 |
| `edition6_validate_migrated_temperature` | CURRENT_SPEC | MATCHED | 0 | content_digest=sha256:1043b4def2a5c2cbb787b84e19633251982f0c025b4e42cfb269347f5a3e910e |
| `edition6_distinct_contract_assertion` | CURRENT_SPEC | MATCHED | None | distinct_contract_digests=2 |
| `bench_consumer_framing` | CURRENT_SPEC | MATCHED | 0 | consumer_line=1 accepted frame, 7 exact round trips and 16 refusals passed. Bench wire representation only; not a uProtocol or vehicle conformance result. |
| `stage_guard_selftest` | HISTORICAL_LOCK | MATCHED | 0 | guard_tests=17, reported_ok=True |
| `conformance_vector_inventory` | CURRENT_SPEC | MEASURED | 0 | edition6_cases_json_published=219, edition6_cases_json_loaded=True, profile_cases_json_published=75, profile_cases_json_loaded=True, result_cases_json_published=8, result_cases_json_loaded=False, conformance_corpus_vectors_published=37, conformance_corpus_vectors_loaded=0, unexercised_published_corp |
| | | | | reason:  |
| `edition5_decision_verifier_selftest` | PREDECESSOR_REGRESSION | MATCHED | 0 | decision_verifier_tests=25, reported_ok=True |
| `release_approval_gate_executed` | PREDECESSOR_REGRESSION | MATCHED | 0 | gate_verdict=REFUSED, gate_refusal=FileNotFoundError:[Errno 2] No such file or directory: 'C:\\workspace\\tmp\\genesis-lane-L4\\release-evidence\\5.0.0\\f449a24253748631d7f4e4328a13a9897238bc16\\decisions.json', decision_records_present=False, publication_authorized_by_automation=False |
| `edition5_full_regression_overlay` | PREDECESSOR_REGRESSION | NOT_RUN | None |  |
| | | | | reason: --spec5 not supplied: the edition-five regression suite was not run here |
| `oaif4_representation_peer` | PREDECESSOR_REGRESSION | NOT_RUN | None |  |
| | | | | reason: --spec4 not supplied: the OAIF-4 representation peer was not run here |
| `overlay_native_and_peer_suites` | HISTORICAL_LOCK | NOT_RUN | None | native_test_modules_tracked=21, peer_sources_tracked=6 |
| | | | | reason: the pinned native environment is not installed here; NOT_RUN is a gap, not a pass, and says nothing about whether the corresponding CI leg succeeded |

## Conformance-vector inventory (measured, not asserted)

```json
{
  "conformance_corpus_manifest_counts": {
    "accept": 23,
    "refuse": 14,
    "total": 37
  },
  "conformance_corpus_vectors_loaded": 0,
  "conformance_corpus_vectors_published": 37,
  "edition6_cases_json_loaded": true,
  "edition6_cases_json_published": 219,
  "loaded_file_names": [
    "bundle.schema.json",
    "cases.json",
    "example-leaves.json",
    "links.json",
    "mappings.json",
    "perception.json",
    "profile-cases.json",
    "profile.json",
    "profile.schema.json",
    "sessions.json",
    "speed.json",
    "typed.json",
    "vehicle.json",
    "work.json"
  ],
  "profile_cases_json_loaded": true,
  "profile_cases_json_published": 75,
  "reproduce": "python -B run_verification.py --worker load-inventory --spec C:/workspace/tmp/gen-spec-main",
  "result_cases_json_loaded": false,
  "result_cases_json_published": 8,
  "specification_files_loaded": 14,
  "unexercised_published_corpus_vectors": 37
}
```

## Scope identities this repository verifies against

- `oaif_6_0_1_release`: tag `1114e5a2ac7ad6d445b9a4d613cb460302673de8` - The released OAIF 6.0.1 specification. This is the identity a conformance claim must name.
- `oaif_6_0_0_format`: format-identifier `oaif/6.0.0` - The wire/semantic format identifier carried in every bundle. It is not a release version: release 6.0.1 still declares format oaif/6.0.0.
- `oaif_main_tip`: branch `1a04f4a1c65047a312e090398404244fdf13baf9` - What the edition-six-main CI job actually verifies today.
- `oaif_5_0_0_tag`: tag `f449a24253748631d7f4e4328a13a9897238bc16` - Predecessor regression identity: the edition-five checker overlay and the retained release-evidence directory name.
- `oaif_4_0_0_tag`: tag `453a17322da7322cc7f901c53063d5ce701bf020` - Predecessor representation peer identity: the candidate job's dialect-4 CLI peer.
- `historical_source_lock`: commit-not-a-tag `375c31866d393bcd2ff56307db25efa4daa2400f` - The locked predecessor whose transferred bytes overlay/ preserves. Neither a tag nor main; a frozen candidate commit.
- `verifier_pin_in_specification`: cross-repository-pin `e46f7f6dbc4040c0819d9e005172fd458fe095f4` - The verifier revision the 6.0.1 release record names for its own candidate review.

## What this run does not establish

- independent_interoperability
- second_independent_implementation
- hardware_or_ecu_behaviour
- runtime_qualification
- production_readiness
- publication_authorisation
- accessibility_or_performance_measurement

## Known limitations

- The reference verifier is maintained by the same estate it checks. Passing its vectors shows this implementation agrees with its own reading of the specification; it is not independent interoperability evidence and it involves no second, unaffiliated implementation.
- overlay/tests/test_native_*.py exercise host bindings compiled against pinned third-party headers on one runner image. A native binding or a local loopback is not device behaviour: no ECU, no accelerator, no hypervisor and no vendor SDK was involved.
- The 50 native reference profiles are recorded as EXECUTABLE_SLICE / NOT_ASSESSED_BY_REFERENCE_TOOL in source-lock.json. That limitation is part of the lock and stage.py refuses a rewritten value.
- Accelerator legs (CUDA, ROCm) require vendor runtimes and GPUs; the MPI, HDF5, DDS, SOME/IP, Matter-TLV, OSI, OpenSCENARIO and TSN slices require their pinned libraries and, for some, a Linux-only toolchain. They are NOT_RUN on a host without them.
- edition5/review.py in final mode needs the CI-only environment GITHUB_SHA, GITHUB_RUN_ID and GITHUB_RUN_ATTEMPT plus a real evidence directory holding decisions.json and the WPnn.md records; this repository retains none, so the release-approval gate is expected to refuse.
- OAIF-verification publishes no GitHub Releases and carries no tags; its version identity is its commit graph plus the pins other repositories declare for it.
- No hosted CI result is claimed by this document. Every number comes from a local run whose exact commands are recorded in the report.

Legs declared 16; executed 12; matched 12; measured-only 1; NOT_RUN 3; mismatch 0. Skipped legs are gaps in this report, never passes.
Artifact digests: `SHA256SUMS` beside this summary.
