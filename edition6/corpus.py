"""Replay the published canonical JSON derivation corpus, representation only.

The corpus's reader and canonical profile predate edition 6. Reuse the
maintained edition-5 implementation rather than pretending RFC 8785's
edition-6 bundle digest defines the older restricted input language.
"""
import hashlib
import json
import shutil
from pathlib import Path
import tempfile
import sys




def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(path):
    def unique(pairs):
        records = dict(pairs)
        require(len(records) == len(pairs), "Duplicate corpus document key")
        return records
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def contained(root, relative):
    path = (root / relative).resolve()
    require(path.is_relative_to(root.resolve()) and path.is_file(), f"Corpus input missing/outside root: {relative}")
    return path


def replay(spec):
    # The predecessor reader initializes a profile registry from its sibling
    # specification data. Stage the actual checked-out data rather than importing
    # a library detached from its schemas or modifying the source checkout.
    with tempfile.TemporaryDirectory() as temporary:
        stage = Path(temporary) / "spec"
        shutil.copytree(spec, stage, ignore=shutil.ignore_patterns(".git"))
        shutil.copytree(Path(__file__).resolve().parents[1] / "edition5" / "oaif", stage / "oaif")
        sys.path.insert(0, str(stage))
        try:
            from oaif.contract import InvalidContract, canonical, load
            return replay_with_reader(spec, InvalidContract, canonical, load)
        finally:
            sys.path.pop(0)
            for name in tuple(sys.modules):
                if name == "oaif" or name.startswith("oaif."):
                    del sys.modules[name]


def replay_with_reader(spec, InvalidContract, canonical, load):
    corpus = spec / "conformance"
    manifest = read(corpus / "manifest.json")
    require(manifest["profile"] == "oaif-canonical-json/1", "Unexpected canonicalization profile")
    rows = manifest["vectors"]
    require(rows and len(rows) == len({row["vector"] for row in rows}) == len({row["path"] for row in rows}),
            "Empty or duplicate corpus inventory")
    require({row["path"] for row in rows} == {p.relative_to(corpus).as_posix()
            for p in (corpus / "vectors").glob("*.json")}, "Corpus file inventory mismatch")
    counts = {key: sum(row["outcome"] == key.upper() for row in rows) for key in ("accept", "refuse")}
    require(manifest["counts"] == {**counts, "total": len(rows)} and sum(counts.values()) == len(rows),
            "Corpus manifest counts mismatch")
    results = []
    for row in rows:
        path = contained(corpus, row["path"])
        raw = path.read_bytes()
        require(len(raw) == row["octets"] and hashlib.sha256(raw).hexdigest() == row["sha256"],
                "Corpus vector byte pin mismatch: " + row["vector"])
        vector = read(path)
        require(vector["vector"] == row["vector"] and vector["outcome"] == row["outcome"],
                "Corpus vector identity mismatch: " + row["vector"])
        item, expected = vector["input"], vector["expected"]
        with tempfile.TemporaryDirectory() as tmp:
            if item["mode"] == "tracked_file":
                path = contained(spec / "examples", Path(item["path"]).relative_to("examples"))
                source = path.read_bytes()
                require(len(source) == item["source_octets"]
                        and hashlib.sha256(source).hexdigest() == item["source_sha256"], row["vector"])
            else:
                require(item["mode"] in ("inline_hex", "inline_text"), "Unknown corpus input mode")
                path = Path(tmp) / "source.json"
                path.write_bytes(bytes.fromhex(item["hex"]) if item["mode"] == "inline_hex"
                                 else item["text"].encode("utf-8"))
            try:
                output = canonical(load(path))
            except InvalidContract as exc:
                require(row["outcome"] == "REFUSE" and expected["refusal"]["message_contains"] in str(exc),
                        f"{row['vector']}: unexpected refusal {exc}")
                observation = {"refusal": str(exc)}
                observed = "REFUSE"
            else:
                observation = dict(canonical_hex=output.hex(), canonical_text=output.decode(),
                                   octets=len(output), sha256=hashlib.sha256(output).hexdigest())
                require(row["outcome"] == "ACCEPT" and observation == expected,
                        f"{row['vector']}: canonical byte mismatch")
                observed = "ACCEPT"
            results.append({"id": row["vector"], "expected": row["outcome"],
                            "observed": observed, "observation": observation})
    return results


if __name__ == "__main__":
    spec, output = map(Path, sys.argv[1:])
    rows = replay(spec)
    output.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rows)} canonicalization vectors matched; representation only")
