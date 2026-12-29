"""Verify the exact source transfer and stage its overlay into a disposable OAIF checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

ROOT = Path(__file__).resolve().parent

LOCK_FORMAT = "oaif-verification.source-lock"
LOCK_REPOSITORY = "zarc-labs/OAIF"
PROFILE_COUNT = 50
PROFILE_FIELDS = ("id", "profile", "profile_version", "exercise_kind", "state",
                  "evidence_basis", "qualification", "qualification_state", "scope")
# The archive is a frozen historical record: every profile is an executable slice that this
# repository's tooling never qualified. Those two fields carry the limitation itself, so a
# rewritten value has to be refused rather than reported as a verified lock.
PROFILE_LIMITATION = {"state": {"EXECUTABLE_SLICE"},
                      "qualification_state": {"NOT_ASSESSED_BY_REFERENCE_TOOL"},
                      "exercise_kind": {"NATIVE", "PEER"},
                      "evidence_basis": {"HOST_BINDING_ONLY", "ABSENCE_REFUTED"}}


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=30)


def identity(data: bytes) -> tuple[str, str, int]:
    return hashlib.sha256(data).hexdigest(), hashlib.sha1(
        f"blob {len(data)}\0".encode("ascii") + data).hexdigest(), len(data)


def manifest_paths(lock: dict) -> list[tuple[str, bytes]]:
    """Read closed, safe paths and exact bytes from the transferred source set."""
    if lock["format"] != LOCK_FORMAT:
        raise ValueError("unrecognized transfer lock")
    if lock.get("repository") != LOCK_REPOSITORY:
        raise ValueError("the transfer lock does not name the pinned upstream repository")
    if not isinstance(lock.get("scope"), str) or not lock["scope"].strip():
        raise ValueError("the transfer lock must record the historical scope limitation")
    if not re.fullmatch(r"[0-9a-f]{40}", lock["origin_revision"]) or not re.fullmatch(
            r"[0-9a-f]{40}", lock["origin_tree"]):
        raise ValueError("source identities must be exact Git object names")
    profiles = lock["native_profiles"]
    if not isinstance(profiles, list) or any(not isinstance(row, dict) for row in profiles):
        raise ValueError("every native reference profile must be a recorded object")
    if len(profiles) != PROFILE_COUNT or len({row.get("profile") for row in profiles}) != PROFILE_COUNT \
            or len({row.get("id") for row in profiles}) != PROFILE_COUNT:
        raise ValueError("the historical native profile archive is incomplete")
    for row in profiles:
        for field in PROFILE_FIELDS:
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"incomplete native reference profile record: {field}")
        for field, allowed in PROFILE_LIMITATION.items():
            if row[field] not in allowed:
                raise ValueError(f"native reference profile {field} contradicts the recorded limitation")
    rows = lock["files"]
    names = [row["path"] for row in rows]
    if names != sorted(set(names)) or not names:
        raise ValueError("transfer paths must be unique and sorted")
    files = []
    for row in rows:
        rel = row["path"]
        path = PurePosixPath(rel)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != rel or "\\" in rel:
            raise ValueError(f"unsafe transfer path: {rel}")
        src = ROOT / "overlay" / path
        if not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(ROOT / "overlay"):
            raise ValueError(f"missing or unsafe overlay file: {rel}")
        data = src.read_bytes()
        if identity(data) != (row["sha256"], row["git_blob_sha1"], row["bytes"]):
            raise ValueError(f"source digest mismatch: {rel}")
        files.append((rel, data))
    actual = sorted(p.relative_to(ROOT / "overlay").as_posix()
                    for p in (ROOT / "overlay").rglob("*") if p.is_file())
    if actual != names:
        raise ValueError("unrecorded overlay files or missing paths")
    return files


def stage(checkout: Path, lock: dict, files: list[tuple[str, bytes]]) -> None:
    checkout = checkout.resolve()
    if checkout == ROOT or checkout.is_relative_to(ROOT):
        raise ValueError("use a separate disposable OAIF checkout")
    if git(checkout, "rev-parse", "HEAD").decode().strip() != lock["origin_revision"]:
        raise ValueError("the checkout is not the exact locked historical OAIF revision")
    if git(checkout, "rev-parse", "HEAD^{tree}").decode().strip() != lock["origin_tree"]:
        raise ValueError("source tree mismatch")
    if git(checkout, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("source checkout must be clean")
    for rel, data in files:
        if git(checkout, "show", f"HEAD:{rel}") != data:
            raise ValueError(f"upstream source object disagrees with transferred bytes: {rel}")
    # At the pinned predecessor the overlays must already be identical. Verify, do not overwrite.
    for rel, data in files:
        target = checkout / rel
        if target.is_symlink() or not target.is_file() or target.read_bytes() != data:
            raise ValueError(f"checkout bytes differ from locked transfer: {rel}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="verify a disposable exact-source Git checkout")
    args = parser.parse_args()
    lock = json.loads((ROOT / "source-lock.json").read_text(encoding="utf-8"))
    files = manifest_paths(lock)
    if args.source:
        stage(args.source, lock, files)
    print(json.dumps({"status": "SOURCE_LOCK_VERIFIED", "files": len(files),
                      "native_profiles": len(lock["native_profiles"]),
                      "origin_revision": lock["origin_revision"],
                      "upstream_checkout_checked": bool(args.source)}, sort_keys=True))


if __name__ == "__main__":
    main()
