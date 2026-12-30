# Retained verification runs

Machine-readable evidence for reference runs of this repository's verifiers. Each directory holds one
run and is named for the exact specification revision that run checked out:

```
verification-runs/<identity>/<specification-revision>/
    verification-report.json   every leg, its command, applicability, expectation, status and counts
    verification-summary.md    the same run in prose, with the authority line and the gap list
    decision-check.json        the per-work-package release-approval gate's verdict document
    vectors.json               one row per edition-six vector: id, expected outcome, observed outcome
    SHA256SUMS                 digests of the four files above
```

`vectors.json` and `decision-check.json` are outputs of the legs, not of this directory: they are what
the workflow's `evidence/` artifact carries on a hosted run, reproduced locally by `run_verification.py`.

## What a run directory is and is not

A directory here records that a named verifier revision executed named legs against a named
specification revision on a named host, and what each leg printed. It is internal engineering
evidence. It is not an independent implementation, not third-party interoperability proof, and not
hardware, runtime or production qualification. `run_verification.py` writes `not_established` and
`authority` into every report so a reader cannot infer more from the file than the file claims.

## Tiers

Every leg carries a tier, and a tier decides what the leg may be said to prove.

| tier | paths | specification identity | a pass here means |
|---|---|---|---|
| `CURRENT_SPEC` | `edition6/` | an OAIF 6.x checkout (`--spec`) | sixth-edition conformance against that exact revision, by this verifier |
| `PREDECESSOR_REGRESSION` | `edition5/`, `candidate/` | OAIF `v5.0.0`, OAIF `v4.0.0` | the fourth- and fifth-edition exercises did not regress. **Never sixth-edition conformance.** |
| `HISTORICAL_LOCK` | `overlay/`, `stage.py` | the `source-lock.json` revision | the frozen transfer is byte-exact and the historical slices still execute in a provisioned environment |
| `archive/` | frozen campaign records | whatever they recorded at the time | nothing current; retained as historical evidence and never rewritten |

A `PREDECESSOR_REGRESSION` or `HISTORICAL_LOCK` pass must never be quoted as evidence that release 6.x
conforms. That is the reason the tier is a field in the JSON report rather than a paragraph in prose.

## Skipped is not passed

Legs that could not execute are written as `NOT_RUN` with the exact missing input, and the run's overall
status becomes `APPLICABLE_LEG_RUNS_MATCHED_WITH_UNEXECUTED_GAPS` rather than a clean pass. No leg was
converted into a pass by absence, and no threshold in this repository was lowered to obtain a match.

## Reproducing a run

Start from a verifier checkout with disposable OAIF checkouts beside it, then:

```sh
python -B run_verification.py \
  --spec /path/to/OAIF-at-6.0.1 \
  --predecessor /path/to/OAIF-at-the-source-lock-revision \
  --spec5 /path/to/OAIF-at-5.0.0 \
  --out-dir /tmp/verification-run
```

`--spec4` adds the OAIF 4.0.0 representation peer; it is POSIX-only, because
`candidate/campaign.mjs` compares the dialect-4 CLI's stdout byte-for-byte and CPython on Windows
terminates its pipe writes with CRLF (measured: `python -B collection/dialect4/cli.py validate
collection/dialect4/contracts/<first>.json | tail -c 6` ends `}\r\n`). `--native-provisioned` asserts
the pinned native environment from `overlay/.github/actions/native-verification` is installed; without
it the native and peer legs are recorded `NOT_RUN`.
