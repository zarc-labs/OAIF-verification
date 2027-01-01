# Clean product specification regression

Run `python clean-release/contract_regression.py PATH_TO_SPECIFICATION` with the declared dependencies installed. Checks exact artifact inventory, sole product-release version source, structural and encoding expectations, normative rule references, trace coverage, portable declaration semantic outcomes and exact numerical/value outcomes. A portable corpus match is not independent implementation, complete semantic qualification, downstream acceptance or publication approval.

The regression also probes maximum-size (4,096) acyclic frame and named-type graphs, cycle refusals, and deep optional typed-value admission/refusal using synthetic data. These checker boundary probes are reported separately from the OAIF portable trace corpus and do not constitute independent qualification.

## Release source identity

`source_identity.py VERIFIER_CHECKOUT SPECIFICATION_CHECKOUT PINNED_CHECKOUT` establishes *what* is being
checked before any corpus result is trusted. It refuses a dirty checkout of any of the three, then requires:

- the specification `HEAD` commit and tree to equal `source-lock.json`;
- the specification version declaration file named by the lock (`VERSION`) to equal the lock's `version`;
- the OAIF release manifest's `dependencies.verifierRevision` to equal the lock's `verifierSource`, so the
  lock cannot silently nominate a different checker than the published release authorized;
- the pinned checkout's `HEAD` to equal that same revision;
- `contract_regression.py` and `requirements.txt` in this working checkout to be byte-identical to the
  pinned revision, which is what makes the executed checker and the frozen checker one and the same.

It prints the resolved identities and SHA-256 digests as JSON and exits non-zero on the first unmet
condition. `test_source_identity.py` holds the negative controls for each of those refusals and runs on the
standard library alone: `python -m unittest discover -s clean-release -p 'test_*.py'`.

The two checker files above are the frozen surface. Changing them changes the published release evidence and
requires a new authorized OAIF technical subject; the identity check fails closed against the old pin until
that happens.
