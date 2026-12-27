"""Verify the checked-out OAIF tree. Run from a disposable copy with edition5 overlaid."""
import hashlib, json, os, re, subprocess, tempfile, unittest
from pathlib import Path
from jsonschema import Draft202012Validator
from oaif.contract import InvalidContract, validate, load, canonical, compare, validate_binding
from oaif.composition import validate_composition
from oaif.value import validate_value
from oaif.catalog import entries
from release_checks import check_evolution, consistent, check_decisions, enforcement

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
        if row["applicability"] == "external":
            require(all(row.get(k,"").strip() for k in ("responsible_role","verification_role",
                    "required_evidence","applicability_condition","release_effect","status")),row)
        if row["review"] == "manual":
            d=row["disposition"]
            require(d["status"] in ("OPEN_MANUAL_REVIEW","OPEN_EXTERNAL_APPLICABILITY")
                    and all(d[k].strip() for k in ("criteria","owner","evidence")),row)
    cases=read("conformance/semantic-cases.json")
    case_by_id={case["id"]:case for case in cases}
    require(len(case_by_id)==len(cases)>=2*len(t["requirements"]),"semantic case uniqueness and minimum coverage")
    mandatory={"R2-negative","R2-unit-negative","R2-alias-positive","R2-alias-unit-negative",
               "R2-widen-negative","R2-conflict-negative","R7-identity-positive","R7-removed-negative"}
    for kind in ("event","stream"):
        mandatory.update({f"R4-{kind}-unit-negative",f"R4-{kind}-unit-positive"})
    require(mandatory <= case_by_id.keys(),"missing boundary or migration evidence")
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
            require(len(set(vectors))==len(vectors) and not referenced.intersection(vectors), "duplicate case reference")
            referenced.update(vectors)
            for name in vectors:
                case=case_by_id[name]
                require(name.startswith(r["id"]+"-"),name)
                actual=run(case["operation"],case["input"])
                expected=case["result"]
                require(actual==expected==r["expected_result"][0 if side=="positive" else 1],(name,actual,expected))
                if side=="negative":
                    require(actual in ("REFUSE","NOT_PROVEN","UNRESOLVED"),(name,actual))
                else:
                    require(actual not in ("REFUSE","NOT_PROVEN","UNRESOLVED"),(name,actual))
    require(referenced==set(case_by_id),"every semantic case is traced")
    print(f"Replayed {len(cases)} semantic cases for {len(obligations)} obligation records")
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

def check_packages(scope):
    packages=scope["work_packages"]
    authority=scope["work_package_authority"]
    require("review_work_packages" not in scope and authority["register"]=="work_packages","duplicate authority")
    states=["COMPLETE","COMPLETE","OPEN_MANUAL_REVIEW","COMPLETE","COMPLETE","COMPLETE",
            "COMPLETE","OPEN_RELEASE_GATE","OPEN_RELEASE_GATE","COMPLETE_CANDIDATE_FREEZE",
            "OPEN_RELEASE_GATE","BLOCKED_BY_RELEASE_GATES"]
    require(set(packages)=={f"WP{i:02}" for i in range(1,13)},"package census")
    require(set(authority["mandatory_for_candidate"])=={f"WP{i:02}" for i in (*range(1,8),10)},"mandatory gates")
    for i,state in enumerate(states,1):
        key=f"WP{i:02}"
        p=packages[key]
        require(p["state"] in authority["allowed_states"] and p["state"]==state and p["acceptance"].strip() and p["owner"].strip()
                and p["evidence"] and all(Path(x).is_file() for x in p["evidence"]),key)
        require(all(dep in packages and dep<key for dep in p["depends_on"]),key)
    require({"WP08","WP09","WP10","WP11"} <= set(packages["WP12"]["depends_on"]),"release prerequisites")


def check_projections(mappings,cases,profiles,obligations):
    by_id={c["id"]:c for c in cases}
    require(len(by_id)==len(cases),"duplicate projection case")
    require(len({x["target"] for x in mappings})==len(mappings),"duplicate target")
    used=set()
    for x in mappings:
        target=x["target"]
        require(set(x["applicable_profiles"]) <= profiles and set(x["semantic_obligations"]) <= obligations,target)
        require(x["assessment"]=="PORTABLE_CASES_RECORDED" and x["direction"]=="OAIF_TO_TARGET",target)
        schema=x["metadata_schema"]
        Draft202012Validator.check_schema(schema)
        require(set(schema["required"])==set(x["required_metadata"])==set(schema["properties"])
                and schema["additionalProperties"] is False,target)
        validator=Draft202012Validator(schema)
        kinds=set()
        for name in x["conformance_cases"]:
            require(name not in used and name in by_id,name)
            used.add(name)
            c=by_id[name]
            require(c["target"]==target,name)
            valid=validator.is_valid(c["input"]) and consistent(target,c["input"])
            require(c["kind"]==("positive" if valid else "negative"),name)
            require(c["result"]==("ACCEPT_METADATA" if valid else "REFUSE_METADATA"),name)
            if valid:
                for key in schema["required"]:
                    require(not validator.is_valid({k:v for k,v in c["input"].items() if k!=key}),key)
            kinds.add(c["kind"])
        require(kinds=={"positive","negative"},target)
    print(f"Checked {len(mappings)} projections and {len(used)} metadata cases")
    require(used==set(by_id),"unreferenced projection case")


def main():
    report=inventory()
    Draft202012Validator(read("schemas/release-gates.schema.json")).validate(read("governance/release-gates.json"))
    gates(read("governance/release-gates.json"))
    report["obligations"]=trace()
    check_evolution(read("conformance/evolution-cases.json"))
    trace_rows=read("governance/requirements-traceability.json")["obligations"]
    enforcement(read("governance/enforcement.json"), trace_rows)
    scope=read("governance/edition5-scope.json")
    check_packages(scope)
    require("contract-only" in Path("README.md").read_text() and "candidate.json" in Path("governance/verification.md").read_text(),"documentation")
    require(entries(),"empty catalog")
    mappings=read("bindings/projections.json")
    Draft202012Validator(read("schemas/projections.schema.json")).validate(mappings)
    check_projections(mappings,read("conformance/projection-cases.json")["cases"],
                      set(read("schemas/profiles.json")["profiles"]) | {"core"},
                      {x["id"] for x in read("governance/requirements-traceability.json")["obligations"]})
    for path in Path("examples").glob("*.yaml"):
        validate(load(path))
    suite=unittest.defaultTestLoader.discover("tests")
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    require(result.wasSuccessful() and result.testsRun>=249,"suite failure or regression")
    report.update(tests=result.testsRun,status="CONTRACT_REVIEW_CANDIDATE")
    Draft202012Validator(read("schemas/baseline.schema.json")).validate(report)
    if os.environ.get("REVIEW_MODE", "candidate") == "final":
        manual={row["id"]:row["disposition"]["owner"] for row in trace_rows if row["review"]=="manual"}
        decision=check_decisions(os.environ["EVIDENCE_DIR"],report["source_revision"],report["verifier"],manual)
        Path("decision-check.json").write_text(json.dumps(decision, indent=2)+"\n")
    Path("candidate.json").write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
