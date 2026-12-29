# Edition 5 contract checks

OAIF Actions overlays this directory on a disposable copy of the exact specification checkout. The SPEC environment variable identifies the immutable Git checkout. Run review.py with the pinned requirements and GitHub run metadata. Only a successful job produces candidate.json. Independent approval remains separate.

`release_checks.py` binds the contract grammar lazily -- `_load_oracle()`, reached from `check_evolution` (its only
user in the module) and from a module `__getattr__` for readers outside it -- so `check_decisions`, `consistent`,
`enforcement` and `SPANS` import on the standard library alone. `tests/test_decision_verifier.py` relies on that and runs from this directory without a specification checkout: `python -B -m unittest discover -s tests -p 'test_decision_verifier.py'`. Its fixtures are synthetic and temporary, written inside a per-test temporary directory; running the suite neither reads nor creates a release approval, and the verifier answers `publication_authorized_by_automation: false` even when every record is consistent. `tests/test_release_evidence.py` still needs a full tree, because its evolution case reads `conformance/evolution-cases.json`.

`check_decisions` binds a record set to one edition through `expected_version`, whose default is the fifth edition's literal. The default is what `review.py` uses, so no live verdict depends on it; a caller that has moved eras names the edition it means.
