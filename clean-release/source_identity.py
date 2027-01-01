"""Verify the frozen specification and its byte-identical release checker."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

CHECKER_FILES = ("contract_regression.py", "requirements.txt")


def load_lock(root):
    lock = json.loads((root / "source-lock.json").read_text(encoding="utf-8"))
    if lock.get("repository") != "zarc-labs/OAIF" or lock.get("versionSource") != "VERSION":
        raise ValueError("Unexpected source-lock repository or version source")
    for key in ("commit", "tree", "verifierSource"):
        if not re.fullmatch(r"[0-9a-f]{40}", lock.get(key, "")):
            raise ValueError(f"Invalid source-lock {key}")
    return lock


def git_identity(root, revision):
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", revision], text=True
    ).strip()


def require_clean(root):
    status = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"], text=True
    )
    if status:
        raise ValueError(f"Dirty checkout: {root}")


def verify(verifier, specification, pinned):
    for root in (verifier, specification, pinned):
        require_clean(root)
    lock = load_lock(verifier)
    if git_identity(specification, "HEAD") != lock["commit"]:
        raise ValueError("Specification commit does not match source lock")
    if git_identity(specification, "HEAD^{tree}") != lock["tree"]:
        raise ValueError("Specification tree does not match source lock")
    # The source lock cannot silently replace the verifier authorized by OAIF.
    release = json.loads((specification / "release.json").read_text(encoding="utf-8"))
    if release["versionSource"] != lock["versionSource"]:
        raise ValueError("Specification version source does not match source lock")
    if release["dependencies"]["verifierRevision"] != lock["verifierSource"]:
        raise ValueError("Verifier revision is not the specification's frozen pin")
    if git_identity(pinned, "HEAD") != lock["verifierSource"]:
        raise ValueError("Pinned verifier checkout does not match source lock")
    hashes = {}
    for name in CHECKER_FILES:
        pin_bytes = (pinned / "clean-release" / name).read_bytes()
        if (verifier / "clean-release" / name).read_bytes() != pin_bytes:
            raise ValueError(f"Active checker differs from frozen verifier: {name}")
        hashes[name] = hashlib.sha256(pin_bytes).hexdigest()
    return {
        "specificationCommit": lock["commit"],
        "specificationTree": lock["tree"],
        "checkerCommit": lock["verifierSource"],
        "verificationCommit": git_identity(verifier, "HEAD"),
        "checkerSha256": hashes,
        "checkerIdentity": "MATCHED",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verifier", type=Path)
    parser.add_argument("specification", type=Path)
    parser.add_argument("pinned", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.verifier, args.specification, args.pinned), indent=2))


if __name__ == "__main__":
    main()
