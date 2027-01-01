"""Verify the frozen specification and its byte-identical release checker."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

CHECKER_FILES = ("contract_regression.py", "requirements.txt")
VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?"


def require_text(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"No usable {label}")
    return value


def load_lock(root):
    lock = json.loads((root / "source-lock.json").read_text(encoding="utf-8"))
    if lock.get("repository") != "zarc-labs/OAIF" or lock.get("versionSource") != "VERSION":
        raise ValueError("Unexpected source-lock repository or version source")
    for key in ("commit", "tree", "verifierSource"):
        if not re.fullmatch(r"[0-9a-f]{40}", require_text(lock.get(key), f"source-lock {key}")):
            raise ValueError(f"Invalid source-lock {key}")
    # A commit alone does not say which contract release it is; the lock must name the version.
    if not re.fullmatch(VERSION_PATTERN, require_text(lock.get("version"), "source-lock version")):
        raise ValueError("Invalid source-lock version")
    return lock


def read_checked(path, label):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        raise ValueError(f"Missing {label}: {path}") from None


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
    declared = read_checked(specification / lock["versionSource"], "version declaration").decode(
        "utf-8"
    ).strip()
    if declared != lock["version"]:
        raise ValueError("Specification version does not match source lock")
    # The source lock cannot silently replace the verifier authorized by OAIF.
    release = json.loads(
        read_checked(specification / "release.json", "release manifest").decode("utf-8")
    )
    if require_text(release.get("versionSource"), "release manifest versionSource") != (
        lock["versionSource"]
    ):
        raise ValueError("Specification version source does not match source lock")
    dependencies = release.get("dependencies")
    if not isinstance(dependencies, dict):
        raise ValueError("Specification release manifest has no usable dependencies block")
    if require_text(
        dependencies.get("verifierRevision"), "release manifest verifierRevision"
    ) != lock["verifierSource"]:
        raise ValueError("Verifier revision is not the specification's frozen pin")
    if git_identity(pinned, "HEAD") != lock["verifierSource"]:
        raise ValueError("Pinned verifier checkout does not match source lock")
    hashes = {}
    for name in CHECKER_FILES:
        pin_bytes = read_checked(pinned / "clean-release" / name, f"frozen checker file {name}")
        if read_checked(verifier / "clean-release" / name, f"active checker file {name}") != pin_bytes:
            raise ValueError(f"Active checker differs from frozen verifier: {name}")
        hashes[name] = hashlib.sha256(pin_bytes).hexdigest()
    return {
        "specificationCommit": lock["commit"],
        "specificationTree": lock["tree"],
        "specificationVersion": lock["version"],
        "checkerCommit": lock["verifierSource"],
        "checkerRef": dependencies.get("verifierRef"),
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
