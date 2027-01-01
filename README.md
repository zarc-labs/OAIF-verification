# OAIF verification

Companion checker for the [frozen OAIF contract release](https://github.com/zarc-labs/OAIF/releases/tag/v7.0.0).
OAIF owns the version declaration, normative schemas, portable conformance vectors and traceability.
This repository verifies the exact source identity in [source-lock.json](source-lock.json).

The checker in [clean-release/](clean-release/) is the implementation referenced by the
frozen release. The hosted workflow verifies the source commit and tree, runs the
entire portable corpus and boundary probes, and retains a machine-readable report.
It does not establish independent implementation, external review, hardware
qualification, downstream acceptance or release authorization.

The checker can be invoked with a checkout of the exact contract revision:
```sh
python -m pip install -r clean-release/requirements.txt
python clean-release/contract_regression.py PATH_TO_SPECIFICATION
```

Git history retains prior evidence; the active checkout contains only the current
contract checker and its controls.
