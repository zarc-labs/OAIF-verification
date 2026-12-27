"""Verify the checked-out OAIF tree. Run from a disposable copy with edition5 overlaid."""
import hashlib, json, os, re, subprocess, tempfile, unittest
from pathlib import Path
from jsonschema import Draft202012Validator
from oaif.contract import InvalidContract, validate, load, canonical, compare, validate_binding
from oaif.composition import validate_composition
from oaif.value import validate_value
from oaif.catalog import entries

def require(condition, detail):
    if not condition:
        raise ValueError(detail)

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def inventory():
    def git(*args):
        return subprocess.check_output(["git", "-C", os.environ["SPEC"], *args])
    sha = git("rev-parse","HEAD").decode().strip()
    require(sha == os.environ["GITHUB_SHA"], "unexpected checkout")
    rows = []
    statuses=read("governance/artifact-status.json")
    require(set(statuses.values()) <= {"normative","informative","governance","conformance","automation"}, "status vocabulary")
    for record in git("ls-tree","-rz","--full-tree",sha).split(b"\0")[:-1]:
        meta, name = record.split(b"\t",1)
        mode, kind, oid = meta.decode().split()
        path = name.decode()
        require(kind=="blob" and mode=="100644" and Path(path).suffix.lower() in
                {".json",".md",".yaml",".yml",".txt","",".csv"}, path)
        require(not path.startswith(("oaif/","tests/","tools/")) and path!="requirements.txt", path)
        data = git("cat-file","blob",oid)
        require(data == Path(path).read_bytes(), path)
        rows.append(dict(path=path,mode=mode,blob=oid,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    require(sorted(statuses)==sorted(x["path"] for x in rows),"classification drift")
    return dict(source_revision=sha,run=os.environ["GITHUB_RUN_ID"],attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                verifier=os.environ["VERIFIER"],files=rows)

def gates(d):
    if (d.get("format")!="oaif.contract-release/1" or d.get("candidate_version")!=Path("VERSION").read_text().strip()
        or d.get("status")!="CONTRACT_REVIEW_CANDIDATE" or d.get("gates")!={
        "contract_conformance":"LOCAL_PASS","binding_catalog_integrity":"LOCAL_PASS",
        "requirements_traceability":"LOCAL_PASS","design_baseline_freeze":"FROZEN"}
        or set(d["evidence"])!=set(d["gates"]) or not all(Path(p).is_file() for p in d["evidence"].values())):
        raise InvalidContract("invalid review gates")

def run(op,d):
    base = load("examples/temperature.json")
    try:
        if op=="validate": validate(d)
        elif op=="canonical":
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/"source.json"
                p.write_text(d["source"],encoding="utf-8")
                return canonical(load(p)).decode()
        elif op=="compose":
            docs=[load("examples/"+n+".yaml") for n in ("embedded_speed","ai_perception","fleet_events","external_observation")]
            return "UNRESOLVED" if validate_composition(d,docs)["unresolved"] else "RESOLVED"
        elif op=="compare": return compare(base,d)["status"]
        elif op=="value": validate_value(base,d)
        elif op=="binding": validate_binding(base,d)
        elif op=="gates": gates(d)
        else: raise ValueError(op)
        return "ACCEPT"
    except InvalidContract:
        return "REFUSE"

def trace():
    t=read("governance/requirements-traceability.json")
    ids=["R"+str(i) for i in range(1,13)]
    require(t["requirement_ids"]==ids==[r["id"] for r in t["requirements"]]==re.findall(
        r"(?m)^\| (R\d+) \|",Path("specification/requirements.md").read_text()),"group IDs")
    core=Path("specification/core.md").read_text()
    obligations=t["obligations"]
    require([r["id"] for r in obligations]==re.findall(r"(?m)^### (OAIF2-\d+)$",core)==
            [f"OAIF2-{n:03}" for n in range(1,107)],"obligation coverage")
    for row in obligations:
        require(row["group"] in ids and row["applicability"] in ("contract","external")
                and row["clause"]=="specification/core.md#"+row["id"].lower(),row)
        for ref in row["checks"]:
            test,method=ref.split("::")
            require(re.search(r"(?m)^    def "+re.escape(method)+r"\(",Path(test).read_text()),ref)
        require(row["checks"] or row["review"] in ("external","manual","inventory","trace","corpus","catalog"),row)
    cases=read("conformance/semantic-cases.json")
    case_by_id={case["id"]:case for case in cases}
    require(len(case_by_id)==len(cases)>=2*len(t["requirements"]),"semantic case uniqueness and minimum coverage")
    referenced=set()
    for r in t["requirements"]:
        path,_,anchor=r["clause"].partition("#")
        source=Path(path).read_text()
        if anchor:
            require(anchor in [re.sub(r"[^\w -]","",h.lower()).replace(" ","-")
                    for h in re.findall(r"(?m)^#+ (.+)$",source)],r["clause"])
        require(r["profiles"] and r["tests"] and all(Path(p).is_file() for p in r["tests"]+[r["schema"]]),r)
        for side in ("positive","negative"):
            vectors=r[side+"_vectors"]
            require(vectors and all(name in case_by_id for name in vectors),(r["id"],side))
            referenced.update(vectors)
            for name in vectors:
                case=case_by_id[name]
                actual=run(case["operation"],case["input"])
                expected=case["result"]
                require(actual==expected,(name,actual,expected))
                if side=="negative":
                    require(actual in ("REFUSE","NOT_PROVEN","UNRESOLVED"),(name,actual))
                else:
                    require(actual not in ("REFUSE","NOT_PROVEN","UNRESOLVED"),(name,actual))
    require(referenced==set(case_by_id),"every semantic case is traced")
    manifest=read("conformance/manifest.json")
    for row in manifest["vectors"]:
        raw=(Path("conformance")/row["path"]).read_bytes()
        require(len(raw)==row["octets"] and hashlib.sha256(raw).hexdigest()==row["sha256"],row)
        vector=json.loads(raw)
        item=vector["input"]
        expected=vector["expected"]
        require(vector["vector"]==row["vector"] and vector["outcome"]==row["outcome"],row)
        with tempfile.TemporaryDirectory() as tmp:
            if item["mode"]=="tracked_file":
                p=Path(item["path"])
                require(p.is_relative_to("examples") and ".." not in p.parts,item)
                source=p.read_bytes()
                require(len(source)==item["source_octets"] and hashlib.sha256(source).hexdigest()==item["source_sha256"],item)
            else:
                p=Path(tmp)/"source.json"
                p.write_bytes(bytes.fromhex(item["hex"]) if item["mode"]=="inline_hex" else item["text"].encode())
            try:
                output=canonical(load(p))
            except InvalidContract as exc:
                require(row["outcome"]=="REFUSE" and expected["refusal"]["message_contains"] in str(exc),(row,str(exc)))
            else:
                require(row["outcome"]=="ACCEPT" and expected==dict(canonical_hex=output.hex(),canonical_text=output.decode(),
                        octets=len(output),sha256=hashlib.sha256(output).hexdigest()),row)
    require(len(manifest["vectors"])==len({r["vector"] for r in manifest["vectors"]})==35,"corpus count")
    return len(obligations)

def main():
    report=inventory()
    Draft202012Validator(read("schemas/release-gates.schema.json")).validate(read("governance/release-gates.json"))
    gates(read("governance/release-gates.json"))
    report["obligations"]=trace()
    packages=read("governance/edition5-scope.json")["work_packages"]
    expected_packages={f"WP{i:02}" for i in range(1,13)}
    require(set(packages)==expected_packages,"single authoritative package set")
    allowed={"COMPLETE","PARTIAL","BLOCKED_EXTERNAL_REPOSITORY","OPEN_MANUAL_REVIEW",
              "OPEN_EXTERNAL_APPLICABILITY","COMPLETE_CANDIDATE_FREEZE","OPEN_RELEASE_GATE",
              "BLOCKED_BY_RELEASE_GATES"}
    for name,p in packages.items():
        require(p["state"] in allowed and p["acceptance"].strip() and p["evidence"]
                and all(Path(x).is_file() for x in p["evidence"]),name)
    require(read("governance/edition5-scope.json")["work_package_authority"]["register"]=="work_packages",
            "work package authority")
    require("contract-only" in Path("README.md").read_text() and "candidate.json" in Path("governance/verification.md").read_text(),"documentation")
    require(entries(),"empty catalog")
    mappings=read("bindings/projections.json")
    Draft202012Validator(read("schemas/projections.schema.json")).validate(mappings)
    projection_cases=read("conformance/projection-cases.json")["cases"]
    case_by_id={x["id"]:x for x in projection_cases}
    require(len({x["target"] for x in mappings})==len(mappings)>=10,"projection coverage")
    for x in mappings:
        require(all(x[k].strip() for k in ("edition","source","projection","refuse","loss")),x)
        require(x["classification"] in ("EXACT","CONDITIONAL","LOSSY","UNSUPPORTED","UNASSESSED"),x)
        require(x["semantic_obligations"] and x["applicable_profiles"],x)
        require(all(case in case_by_id for case in x["conformance_cases"]),x["target"])
        require(all(case_by_id[case]["target"]==x["target"] for case in x["conformance_cases"]),x["target"])
    for path in Path("examples").glob("*.yaml"):
        validate(load(path))
    suite=unittest.defaultTestLoader.discover("tests")
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    require(result.wasSuccessful() and result.testsRun>=242,"suite failure or regression")
    report.update(tests=result.testsRun,status="CONTRACT_REVIEW_CANDIDATE")
    Draft202012Validator(read("schemas/baseline.schema.json")).validate(report)
    Path("candidate.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
