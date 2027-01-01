# OAIF verification

Companion checker for the [frozen OAIF contract release](https://github.com/zarc-labs/OAIF/releases/tag/v7.0.0).
OAIF owns the version declaration, normative schemas, portable conformance vectors and traceability.
This repository verifies the exact source identity in [source-lock.json](source-lock.json), which names the
contract commit, tree, release version and frozen checker revision together.

The checker in [clean-release/](clean-release/) is the implementation referenced by the
frozen release. The hosted workflow verifies the source commit and tree, cross-checks the frozen
verifier revision against the OAIF release manifest, compares the active checker
and requirements byte-for-byte with that pinned revision, then executes the pinned
checker. It retains machine-readable source identity and corpus reports, including
boundary probes.
It does not establish independent implementation, external review, hardware
qualification, downstream acceptance or release authorization.

The checker can be invoked with a checkout of the exact contract revision:
```sh
python -m pip install -r clean-release/requirements.txt
python clean-release/contract_regression.py PATH_TO_SPECIFICATION
```

Git history retains prior evidence; the active checkout contains only the current
contract checker and its controls.

The frozen verifier dependency ref in the OAIF release manifest must be retained
for reproducibility; it is not an active product implementation or an alternate
contract version. Changes to frozen checker bytes require a new, authorized OAIF
technical subject rather than silently changing the published release evidence.
