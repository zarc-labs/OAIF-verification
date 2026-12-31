"""OAIF clean-release structural, encoding and traceability checks.

Checks the portable semantic and exact-value corpus; does not establish independent implementation or approval.
"""
import argparse
import copy
import json
from decimal import Decimal
from pathlib import Path
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

CORPORA = {
    "semantic-library": "semantic-library",
    "composition": "composition",
    "timing": "timing",
    "interaction": "interaction",
    "representations": "representations",
    "module-set": "module-set",
    "module-set.extended": "module-set",
    "module-set.domain": "module-set",
    "engineering-package": "engineering-package",
    "value-document": "value-document",
    "measurement-document": "measurement-document",
    "domain-catalog": "domain-catalog",
}

def read(path):
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs, parse_constant=nonfinite, parse_float=Decimal)
    scalar_sequences(value)
    return value

def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate name")
        result[key] = value
    return result

def nonfinite(token):
    raise ValueError("nonfinite token")

def scalar_sequences(value):
    if isinstance(value, str):
        value.encode("utf-8", errors="strict")
    elif isinstance(value, dict):
        for k, v in value.items():
            scalar_sequences(k)
            scalar_sequences(v)
    elif isinstance(value, list):
        for item in value:
            scalar_sequences(item)

def parse_text(text):
    try:
        # Encode/decode the supplied text explicitly, including the BOM control.
        text.encode("utf-8", errors="strict")
        if text.startswith("\ufeff"):
            raise ValueError("BOM")
        value = json.loads(text, object_pairs_hook=unique_pairs,
                           parse_constant=nonfinite, parse_float=Decimal)
        if not isinstance(value, dict):
            raise ValueError("object required")
        scalar_sequences(value)
        return "PARSE_ADMIT"
    except (ValueError, UnicodeError):
        return "PARSE_REFUSE"

def mutate(doc, operation, remove=False):
    pointer = operation if remove else operation["path"]
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")]
    node = doc
    for part in parts[:-1]:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if isinstance(node, list) and parts[-1] == "-" and not remove:
        node.append(copy.deepcopy(operation["value"]))
        return
    key = int(parts[-1]) if isinstance(node, list) else parts[-1]
    if remove:
        del node[key]
    else:
        node[key] = copy.deepcopy(operation["value"])

from fractions import Fraction
from math import gcd

U64=2**64-1
S64=2**63
NUMERIC={f"{kind}{bits}" for kind in ("int","uint") for bits in (8,16,32,64)} | {"float16","float32","float64"}

class Refusal(ValueError):
    pass

def require(test, code):
    if not test: raise Refusal(code)

def index(rows, code):
    result={}
    for row in rows:
        require(row["id"] not in result, code)
        result[row["id"]]=row
    return result

def acyclic(graph, code):
    """Traverse directed edges without dependence on Python's call-stack limit."""
    active = set()
    done = set()
    for root in graph:
        if root in done:
            continue
        active.add(root)
        work = [(root, iter(graph.get(root, ())))]
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is None:
                work.pop()
                active.remove(node)
                done.add(node)
                continue
            require(child not in active, code)
            if child not in done:
                active.add(child)
                work.append((child, iter(graph.get(child, ()))))

def fraction(x):
    return Fraction(int(x["numerator"]),int(x["denominator"]))

def ratio(x, bound="SEM_RATIONAL_BOUND", reduced="SEM_RATIONAL_REDUCED", signed=False):
    n,d=int(x["numerator"]),int(x["denominator"])
    require((-S64<=n<S64 if signed else 0<n<=U64) and 0<d<=U64,bound)
    require(gcd(abs(n),d)==1,reduced)
    return Fraction(n,d)

def rational_output(value):
    return {"numerator":str(value.numerator),"denominator":str(value.denominator)}

def storage_limits(storage):
    signed=not storage.startswith("u")
    bits=int(storage[3:] if signed else storage[4:])
    return (-(2**(bits-1)),2**(bits-1)-1) if signed else (0,2**bits-1)

def check_fields(field, units, quantities, frames, types, prefix):
    typ=field["type"]
    comp=prefix=="CMP"
    require(not typ.startswith("@") or typ[1:] in types,"CMP_TYPE" if comp else "SEM_UNRESOLVED_TYPE")
    require(("quantity" in field)==("unit" in field),prefix+"_QUANTITY_PAIR" if comp else "SEM_FIELD_QUANTITY_PAIR")
    if "quantity" in field:
        q,u=field["quantity"],field["unit"]
        require(q in quantities,"CMP_QUANTITY_REFERENCE" if comp else "SEM_UNRESOLVED_QUANTITY")
        require(u in units,"CMP_QUANTITY_REFERENCE" if comp else "SEM_UNRESOLVED_UNIT")
        require(quantities[q]["dimension"]==units[u]["dimension"],"CMP_DIMENSION" if comp else "SEM_FIELD_DIMENSION")
        require(typ in NUMERIC or (typ.startswith("@") and types[typ[1:]]["kind"]=="fixed"),"CMP_QUANTITY_TYPE" if comp else "SEM_FIELD_TYPE")
    if "frame" in field:require(field["frame"] in frames,"CMP_FRAME" if comp else "SEM_UNRESOLVED_FRAME")

def library_tables(d):
    return tuple(index(d[key],"SEM_DUPLICATE_ID") for key in ("units","quantities","frames","types"))

def library(d):
    units,quantities,frames,types=library_tables(d)
    for u in units.values():
        ratio(u["scale"]);ratio(u["offset"],signed=True)
    for q in quantities.values():
        require(q["unit"] in units,"SEM_UNRESOLVED_UNIT")
        require(q["dimension"]==units[q["unit"]]["dimension"],"SEM_QUANTITY_DIMENSION")
        u=units[q["unit"]]
        require(fraction(u["scale"])==1 and fraction(u["offset"])==0,"SEM_CANONICAL_UNIT")
    for f in frames.values():
        require(len(f["axes"])==len(set(f["axes"])),"SEM_DUPLICATE_AXIS")
        if "parent" in f:require(f["parent"] in frames,"SEM_UNRESOLVED_FRAME")
    acyclic({k:[v["parent"]] if "parent" in v else [] for k,v in frames.items()},"SEM_FRAME_CYCLE")
    graph={}
    for ident,t in types.items():
        k=t["kind"]
        names=[f["type"] for f in t["fields"]] if k=="record" else [t["element"]] if k in {"array","sequence","optional","tensor"} else [t["valueType"]] if k=="map" else [a["type"] for a in t["alternatives"]] if k=="variant" else []
        if k=="variant":require(len({a["tag"] for a in t["alternatives"]})==len(t["alternatives"]),"SEM_DUPLICATE_ALTERNATIVE")
        graph[ident]=[name[1:] for name in names if name.startswith("@")]
        require(all(ref in types for ref in graph[ident]),"SEM_UNRESOLVED_TYPE")
    acyclic(graph,"SEM_TYPE_CYCLE")
    from math import prod
    for ident,t in types.items():
        if t["kind"]=="tensor":
            element=t["element"]
            require(element in NUMERIC or (element.startswith("@") and types[element[1:]]["kind"]=="fixed"),"SEM_TENSOR_ELEMENT")
            require(prod(t["shape"])<=1048576,"SEM_TENSOR_SIZE")
        if t["kind"] in {"enum","flags"}:
            symbols=t["symbols"]
            require(len({x["name"] for x in symbols})==len(symbols),"SEM_DUPLICATE_SYMBOL_NAME")
            values=[int(x["value"]) for x in symbols]
            require(len(set(values))==len(values),"SEM_DUPLICATE_SYMBOL_VALUE")
            require(all(0<=v<2**t["bits"] for v in values),"SEM_SYMBOL_BOUND")
            if t["kind"]=="flags":require(all(v>0 and v&(v-1)==0 for v in values),"SEM_FLAG_BIT")
        elif t["kind"]=="fixed":
            ratio(t["scale"]);ratio(t["offset"],signed=True)
        elif t["kind"]=="record":
            fs=t["fields"]
            require(len({x["name"] for x in fs})==len(fs),"SEM_DUPLICATE_FIELD")
            for f in fs:check_fields(f,units,quantities,frames,types,"SEM")
            graph[ident]=[f["type"][1:] for f in fs if f["type"].startswith("@")]
    acyclic(graph,"SEM_TYPE_CYCLE")

def matching_library(d,lib,code):
    require(d["library"]=={"id":lib["library"],"version":lib["version"]},code)

def composition(d,lib):
    matching_library(d,lib,"CMP_LIBRARY")
    units,quantities,frames,types=library_tables(lib)
    groups=index(d["groups"],"CMP_DUPLICATE_ID")
    instances=index(d["instances"],"CMP_DUPLICATE_ID")
    links=index(d["links"],"CMP_DUPLICATE_ID")
    components={}
    for c in d["components"]:
        key=(c["id"],c["version"])
        require(key not in components,"CMP_DUPLICATE_ID")
        ports=index(c["ports"],"CMP_DUPLICATE_PORT")
        for p in ports.values():check_fields(p,units,quantities,frames,types,"CMP")
        components[key]=ports
    for g in groups.values():
        if "parent" in g:require(g["parent"] in groups,"CMP_GROUP_REFERENCE")
    acyclic({k:[v["parent"]] if "parent" in v else [] for k,v in groups.items()},"CMP_GROUP_CYCLE")
    for i in instances.values():
        require(i["group"] in groups,"CMP_GROUP_REFERENCE")
        require((i["component"],i["version"]) in components,"CMP_COMPONENT_REFERENCE")
    def endpoint(ep):
        require(ep["instance"] in instances,"CMP_ENDPOINT")
        i=instances[ep["instance"]]
        ports=components[(i["component"],i["version"])]
        require(ep["port"] in ports,"CMP_ENDPOINT")
        return ports[ep["port"]]
    graph={};targets=set()
    for link in links.values():
        source,target=link["source"],link["target"]
        a,b=endpoint(source),endpoint(target)
        require(a["direction"]=="out" and b["direction"]=="in","CMP_DIRECTION")
        require(source["instance"]!=target["instance"],"CMP_SELF_LINK")
        require(all(a.get(k)==b.get(k) for k in ("type","quantity","unit","frame")),"CMP_LINK_SEMANTICS")
        key=(target["instance"],target["port"])
        require(key not in targets,"CMP_MULTIPLE_PRODUCERS")
        targets.add(key)
        graph.setdefault(source["instance"],[]).append(target["instance"])
    acyclic(graph,"CMP_LINK_CYCLE")

    # Cardinality and configuration viewpoints use the same port and link tables.
    def bounds(p):
        c=p.get("cardinality",{"minimum":0,"maximum":1 if p["direction"]=="in" else 4096})
        require(c["minimum"]<=c["maximum"] and (p["direction"]!="in" or c["maximum"]<=1),"CMP_CARDINALITY")
        return c["minimum"],c["maximum"]
    for ports in components.values():
        for p in ports.values():bounds(p)
    def count_ports(active,selected):
        counts={}
        for lid in selected:
            link=links[lid]
            for ep in (link["source"],link["target"]):
                key=(ep["instance"],ep["port"])
                counts[key]=counts.get(key,0)+1
        for ident in active:
            i=instances[ident]
            for port,p in components[(i["component"],i["version"])].items():
                lo,hi=bounds(p)
                require(lo<=counts.get((ident,port),0)<=hi,"CMP_CARDINALITY")
    count_ports(instances,links)
    for c in index(d.get("configurations",[]),"CMP_DUPLICATE_ID").values():
        active,selected=set(c["instances"]),set(c["links"])
        require(active<=instances.keys() and selected<=links.keys(),"CMP_CONFIGURATION_REFERENCE")
        require(all(links[lid]["source"]["instance"] in active and links[lid]["target"]["instance"] in active for lid in selected),"CMP_CONFIGURATION_CLOSURE")
        count_ports(active,selected)
    for v in index(d.get("viewpoints",[]),"CMP_DUPLICATE_ID").values():
        active,selected=set(v["instances"]),set(v["links"])
        require(set(v["groups"])<=groups.keys() and active<=instances.keys() and selected<=links.keys(),"CMP_VIEW_REFERENCE")
        require(all(links[lid]["source"]["instance"] in active and links[lid]["target"]["instance"] in active for lid in selected),"CMP_VIEW_CLOSURE")

def unsigned(x):
    value=int(x);require(0<=value<=U64,"TIME_BOUND");return value

def timing(d):
    clocks,obs,budgets=(index(d[k],"TIME_DUPLICATE") for k in ("clocks","observations","budgets"))
    for c in clocks.values():
        unsigned(c["tickNs"]["numerator"]);unsigned(c["tickNs"]["denominator"])
        ratio(c["tickNs"],"TIME_BOUND","TIME_RATIONAL")
    for o in obs.values():
        require(o["clock"] in clocks,"TIME_CLOCK")
        require(-S64<=int(o["ticks"])<S64,"TIME_BOUND")
        unsigned(o["uncertaintyNs"])
    for b in budgets.values():
        require(b["clock"] in clocks,"TIME_CLOCK")
        index(b["stages"],"TIME_DUPLICATE")
        deadline=unsigned(b["deadlineNs"])
        unsigned(b["freshnessNs"])
        total=unsigned(b["uncertaintyNs"])+sum(unsigned(s["durationNs"]) for s in b["stages"])
        require(total<=deadline,"TIME_DEADLINE")

    for c in index(d.get("correspondences",[]),"TIME_DUPLICATE").values():
        require(c["sourceClock"] in clocks and c["targetClock"] in clocks,"TIME_CLOCK")
        require(c["sourceClock"]!=c["targetClock"],"TIME_CORRESPONDENCE")
        ratio(c["rate"],"TIME_BOUND","TIME_RATIONAL")
        ratio(c["offsetNs"],"TIME_BOUND","TIME_RATIONAL",signed=True)
        a,b=int(c["minimumSourceTick"]),int(c["maximumSourceTick"])
        require(-S64<=a<S64 and -S64<=b<S64,"TIME_BOUND")
        require(a<=b,"TIME_INTERVAL")
        unsigned(c["uncertaintyNs"])

def interaction(d,lib,clock_context=None):
    matching_library(d,lib,"IQ_LIBRARY")
    types=library_tables(lib)[3]
    queries=index(d.get("queries",[]),"IQ_QUERY_ID")
    for q in queries.values():
        require(q["requestType"] in types,"IQ_TYPE")
        os=index(q["outcomes"],"IQ_OUTCOME_ID").values()
        require(sorted(o["kind"] for o in os)==["declined","success","unavailable"],"IQ_OUTCOME_KIND")
        for o in os:
            require(("payloadType" in o)==(o["kind"]=="success"),"IQ_PAYLOAD")
            if "payloadType" in o:require(o["payloadType"] in types,"IQ_TYPE")

    tasks=index(d.get("tasks",[]),"IQ_PATTERN_ID")
    events=index(d.get("events",[]),"IQ_PATTERN_ID")
    streams=index(d.get("streams",[]),"IQ_PATTERN_ID")
    properties=index(d.get("properties",[]),"IQ_PATTERN_ID")
    lifecycles=index(d.get("lifecycles",[]),"IQ_PATTERN_ID")
    names=[q["id"] for q in d.get("queries",[])]+list(tasks)+list(events)+list(streams)+list(properties)+list(lifecycles)
    require(len(names)==len(set(names)),"IQ_PATTERN_ID")
    for t in tasks.values():
        require(all(t[k] in types for k in ("requestType","progressType","resultType","errorType")),"IQ_TYPE")
    for t in events.values():require(t["payloadType"] in types,"IQ_TYPE")
    for t in streams.values():
        require(t["itemType"] in types,"IQ_TYPE")
        if "qos" in t:
            q=t["qos"]; require(0<int(q["maxInterSampleNs"])<=U64,"IQ_QOS")
            require(q["reliability"]!="reliable" or (t["sequencePolicy"]=="contiguous" and q["overflow"]=="block"),"IQ_QOS")
    for p in properties.values():require(p["valueType"] in types,"IQ_TYPE")
    histories=index(d.get("taskHistories",[])+d.get("eventSamples",[])+d.get("streamHistories",[])+d.get("propertySamples",[])+d.get("lifecycleHistories",[])+d.get("queryHistories",[]),"IQ_HISTORY_ID")
    clocks=index(clock_context["clocks"],"TIME_DUPLICATE") if clock_context is not None else {}
    def payload(typ,value):typed_value("@"+typ,value,types,clocks)
    for h in d.get("queryHistories",[]):
        require(h["query"] in queries,"IQ_HISTORY_REFERENCE")
        q=queries[h["query"]]
        payload(q["requestType"],h["request"])
        require(h["complete"]==("outcome" in h),"IQ_COMPLETE")
        outcomes={o["id"]:o for o in q["outcomes"]}
        if "outcome" not in h:
            require("payload" not in h,"IQ_PAYLOAD")
        else:
            require(h["outcome"] in outcomes,"IQ_QUERY_OUTCOME")
            o=outcomes[h["outcome"]]
            require(("payload" in h)==(o["kind"]=="success"),"IQ_PAYLOAD")
            if "payload" in h:payload(o["payloadType"],h["payload"])
    terminals={"declined","succeeded","failed","cancelled"}
    for h in d.get("taskHistories",[]):
        require(h["task"] in tasks,"IQ_HISTORY_REFERENCE")
        t=tasks[h["task"]]
        previous=None
        for step in h["steps"]:
            stage=step["stage"]
            require(previous not in terminals,"IQ_TERMINAL")
            require(stage in ({None:{"requested"},"requested":{"accepted","declined"},"accepted":{"progress","succeeded","failed","cancelled"},"progress":{"progress","succeeded","failed","cancelled"}}.get(previous,set())),"IQ_TRANSITION")
            if stage=="cancelled":require(t["cancellable"],"IQ_CANCELLATION")
            field={"requested":"requestType","progress":"progressType","succeeded":"resultType","failed":"errorType"}.get(stage)
            require(("payload" in step)==(field is not None),"IQ_PAYLOAD")
            if field:payload(t[field],step["payload"])
            previous=stage
        require(h["complete"]==(previous in terminals),"IQ_COMPLETE")
    for sample in d.get("eventSamples",[]):
        require(sample["event"] in events,"IQ_HISTORY_REFERENCE")
        payload(events[sample["event"]]["payloadType"],sample["payload"])
    for h in d.get("streamHistories",[]):
        require(h["stream"] in streams,"IQ_HISTORY_REFERENCE")
        t=streams[h["stream"]]
        prev=-1; prev_time=None
        for sample in h["samples"]:
            n=sample["sequence"]
            require(n==prev+1 if t["sequencePolicy"]=="contiguous" else n>prev,"IQ_SEQUENCE")
            payload(t["itemType"],sample["payload"])
            prev=n
            require(("elapsedNs" in sample)==("qos" in t),"IQ_QOS_HISTORY")
            if "qos" in t:
                now=int(sample["elapsedNs"])
                require(0<=now<=U64 and (now==0 if prev_time is None else 0<now-prev_time<=int(t["qos"]["maxInterSampleNs"])),"IQ_QOS_HISTORY")
                prev_time=now
    for sample in d.get("propertySamples",[]):
        require(sample["property"] in properties,"IQ_HISTORY_REFERENCE")
        p=properties[sample["property"]]
        require(sample["observation"]!="accepted-write" or p["access"]=="read-write","IQ_PROPERTY_WRITE")
        payload(p["valueType"],sample["value"])
    for model in lifecycles.values():
        states=set(model["states"]); terminal=set(model["terminal"])
        require(model["initial"] in states and terminal<=states,"IQ_LIFECYCLE")
        transitions=index(model["transitions"],"IQ_LIFECYCLE"); keys=set(); edges={}
        for t in transitions.values():
            key=(t["from"],t["trigger"])
            require(t["from"] in states and t["to"] in states and t["from"] not in terminal and key not in keys,"IQ_LIFECYCLE")
            keys.add(key);edges.setdefault(t["from"],[]).append(t["to"])
        seen=set(); pending=[model["initial"]]
        while pending:
            state=pending.pop()
            if state not in seen:
                seen.add(state);pending.extend(edges.get(state,[]))
        require(seen==states,"IQ_LIFECYCLE")
        reverse={}
        for src, targets in edges.items():
            for dst in targets:reverse.setdefault(dst,[]).append(src)
        can_finish=set(); pending=list(terminal)
        while pending:
            state=pending.pop()
            if state not in can_finish:
                can_finish.add(state);pending.extend(reverse.get(state,[]))
        policy=model.get("terminationPolicy")
        require(("nonterminatingStates" in model)==(policy=="mixed"),"IQ_LIFECYCLE")
        if policy=="finite":
            require(bool(terminal) and can_finish==states,"IQ_LIFECYCLE")
        elif policy=="continuous":
            require(not terminal and all(edges.get(state) for state in states),"IQ_LIFECYCLE")
        elif policy=="mixed":
            require(bool(terminal) and set(model["nonterminatingStates"])==states-can_finish,"IQ_LIFECYCLE")
        else:
            require(bool(terminal),"IQ_LIFECYCLE")
    for h in d.get("lifecycleHistories",[]):
        require(h["lifecycle"] in lifecycles,"IQ_HISTORY_REFERENCE")
        m=lifecycles[h["lifecycle"]]; state=m["initial"]
        require(h["initial"]==state,"IQ_LIFECYCLE_HISTORY")
        ts={t["id"]:t for t in m["transitions"]}
        for ident in h["transitions"]:
            require(ident in ts and ts[ident]["from"]==state,"IQ_LIFECYCLE_HISTORY")
            state=ts[ident]["to"]
        require(h["complete"]==(state in m["terminal"]),"IQ_LIFECYCLE_HISTORY")
    def version(v):return tuple((len(part),part) for part in v.split("."))
    providers=index(d.get("providers",[]),"IQ_OFFER"); requirements=index(d.get("requirements",[]),"IQ_REQUIREMENT")
    for provider in providers.values():
        keys=set()
        for o in provider["offers"]:
            k=(o["pattern"],o["version"])
            require(o["pattern"] in names and k not in keys,"IQ_OFFER")
            keys.add(k)
    for r in requirements.values():
        require(r["pattern"] in names and version(r["minimumVersion"])<=version(r["maximumVersion"]),"IQ_REQUIREMENT")
    matches={}
    for rid,r in requirements.items():
        matches[rid]={(pid,o["version"]) for pid,p in providers.items() for o in p["offers"] if o["pattern"]==r["pattern"] and version(r["minimumVersion"])<=version(o["version"])<=version(r["maximumVersion"]) and set(r["features"])<=set(o["features"])}
    for sel in index(d.get("selections",[]),"IQ_SELECTION").values():
        require(sel["requirement"] in matches,"IQ_SELECTION")
        eligible=matches[sel["requirement"]]
        if sel["outcome"]=="selected":
            require("provider" in sel and "version" in sel and (sel["provider"],sel["version"]) in eligible,"IQ_SELECTION")
        else: require("provider" not in sel and "version" not in sel and not eligible,"IQ_SELECTION")

def representations(d,lib):
    matching_library(d,lib,"BM_LIBRARY")
    types=library_tables(lib)[3]
    ms=index(d["mappings"],"BM_ID").values()
    require(len({(m["type"],m["representation"]) for m in ms})==len(ms),"BM_PAIR")
    for m in ms:
        require(m["type"] in types,"BM_TYPE")
        k=types[m["type"]]["kind"]
        rep=m["representation"]
        if rep=="json-integer-53" and k in {"enum","flags"}:
            values=[int(x["value"]) for x in types[m["type"]]["symbols"]]
            exact=(max(values) if k=="enum" else sum(values))<=2**53-1
            classification="exact" if exact else "conditional"
        elif rep=="utf8-prefix" and k=="boundedText":
            require("maxUtf8Bytes" in m,"BM_PARAMETER")
            classification="exact" if m["maxUtf8Bytes"]>=types[m["type"]]["maxUtf8Bytes"] else "lossy"
        else:
            exact=k in {"enum","flags"} if rep=="decimal-integer-text" else k=="boundedText" if rep=="utf8-text" else k=="boundedBytes" if rep=="octets" else False
            classification="exact" if exact else "unsupported"
        require(("maxUtf8Bytes" in m)==(rep=="utf8-prefix" and k=="boundedText"),"BM_PARAMETER")
        require(m["classification"]==classification,"BM_CLASSIFICATION")
        require(m["reason"]=={"exact":"exact-value-domain","unsupported":"kind-mismatch","conditional":"restricted-integer-domain","lossy":"explicit-prefix-loss"}[classification],"BM_REASON")
    mappings={m["id"]:m for m in ms}
    for t in index(d.get("trials",[]),"BM_TRIAL_ID").values():
        require(t["mapping"] in mappings,"BM_TRIAL_REFERENCE")
        m=mappings[t["mapping"]]
        source=t["input"]
        typed_value("@"+m["type"],source,types,{})
        rep=m["representation"]
        refused=m["classification"]=="unsupported" or rep=="json-integer-53" and int(source)>2**53-1
        require(t["outcome"]==("refused" if refused else "represented"),"BM_TRIAL_OUTCOME")
        if refused:continue
        output=source
        if rep=="json-integer-53":output=int(source)
        elif rep=="utf8-prefix":
            output=source.encode("utf-8")[:m["maxUtf8Bytes"]].decode("utf-8",errors="ignore")
        require(type(output) is type(t["output"]) and output==t["output"],"BM_TRIAL_OUTPUT")
        require(t["loss"]==(rep=="utf8-prefix" and output!=source),"BM_TRIAL_LOSS")

def semantic_result(name,d,lib):
    try:
        if name=="semantic-library":library(d)
        elif name=="timing":timing(d)
        elif name=="composition":composition(d,lib)
        elif name=="interaction":interaction(d,lib)
        elif name=="representations":representations(d,lib)
        elif name=="engineering-package":engineering_package(d)
        elif name=="value-document":value_document(d)
        elif name=="measurement-document":measurement_document(d)
        elif name=="domain-catalog":domain_catalog(d)
        else:
            lib=d["semanticLibrary"];library(lib)
            for key,fn in [("composition",composition),("timing",timing),("interaction",interaction),("representations",representations)]:
                if key in d:
                    if key=="timing":fn(d[key])
                    elif key=="interaction":fn(d[key],lib,d.get("timing"))
                    else:fn(d[key],lib)
            if "values" in d:
                value_document({"semanticLibrary":lib,"entries":d["values"],**({"timing":d["timing"]} if "timing" in d else {})})
            if "measurements" in d:
                measurement_document({"semanticLibrary":lib,"timing":d["timing"],"measurements":d["measurements"]})
            if "domainCatalog" in d:
                catalog=d["domainCatalog"];domain_catalog(catalog)
                match=[item["document"] for item in catalog["libraries"] if (item["document"]["library"],item["document"]["version"])==(lib["library"],lib["version"])]
                require(len(match)==1 and match[0]==lib and canonical_document(match[0])==canonical_document(lib),"MODULE_CATALOG_LIBRARY")
        return "ADMIT"
    except Refusal as e:return str(e)

def semantic_value(c,lib):
    units,qs,frames,types=library_tables(lib)
    kind=c["kind"]
    if kind=="unit":
        q=qs[c["quantity"]];a,b=units[c["from"]],units[c["to"]]
        if q["dimension"]!=a["dimension"] or q["dimension"]!=b["dimension"]:return "VALUE_DIMENSION"
        return rational_output((fraction(c["input"])*fraction(a["scale"])+fraction(a["offset"])-fraction(b["offset"]))/fraction(b["scale"]))
    t=types[c["type"]]
    if kind=="fixed-decode":
        raw=int(c["raw"]);lo,hi=storage_limits(t["storage"])
        if not lo<=raw<=hi:return "VALUE_OVERFLOW"
        return rational_output(raw*fraction(t["scale"])+fraction(t["offset"]))
    if kind=="fixed-encode":
        raw=(fraction(c["input"])-fraction(t["offset"]))/fraction(t["scale"])
        mode=c.get("rounding",t["rounding"])
        if mode=="reject" and raw.denominator!=1:return "VALUE_FRACTION"
        n=round(raw) if mode=="nearest-even" else raw.numerator//raw.denominator
        lo,hi=storage_limits(t["storage"])
        return str(n) if lo<=n<=hi else "VALUE_OVERFLOW"
    if kind=="boundedText":return "ADMIT" if len(c["input"].encode("utf-8"))<=c.get("maxUtf8Bytes",t["maxUtf8Bytes"]) else "VALUE_LENGTH"
    if kind=="boundedBytes":return "ADMIT" if len(c["octets"])<=c.get("maxBytes",t["maxBytes"]) and all(type(x) is int and 0<=x<=255 for x in c["octets"]) else "VALUE_LENGTH"
    raise AssertionError(kind)

def timing_value(c,d):
    clocks,obs,budgets=(index(d[k],"TIME_DUPLICATE") for k in ("clocks","observations","budgets"))
    kind=c["kind"]
    if kind=="correspondence":
        mappings=index(d.get("correspondences",[]),"TIME_DUPLICATE")
        if c["correspondence"] not in mappings:return "TIME_CORRESPONDENCE"
        if c["observation"] not in obs:return "TIME_CLOCK"
        m,a=mappings[c["correspondence"]],obs[c["observation"]]
        if a["clock"]!=m["sourceClock"]:return "TIME_CROSS_CLOCK"
        ticks=int(a["ticks"])
        if not int(m["minimumSourceTick"])<=ticks<=int(m["maximumSourceTick"]):return "TIME_INTERVAL"
        rate=fraction(m["rate"])
        source=ticks*fraction(clocks[a["clock"]]["tickNs"])
        target=(source*rate+fraction(m["offsetNs"]))/fraction(clocks[m["targetClock"]]["tickNs"])
        uncertainty=int(a["uncertaintyNs"])*rate+int(m["uncertaintyNs"])
        return {"targetTicks":rational_output(target),"uncertaintyNs":rational_output(uncertainty)}
    if kind=="time-from-epoch":
        a=obs[c["observation"]];return rational_output(int(a["ticks"])*fraction(clocks[a["clock"]]["tickNs"]))
    a,b=obs[c["from"]],obs[c["to"]]
    if a["clock"]!=b["clock"]:return "TIME_CROSS_CLOCK"
    elapsed=(int(b["ticks"])-int(a["ticks"]))*fraction(clocks[a["clock"]]["tickNs"])
    if kind=="elapsed":return rational_output(elapsed)
    budget=budgets[c["budget"]]
    if budget["clock"]!=a["clock"]:return "TIME_CROSS_CLOCK"
    if elapsed<0:return "TIME_NEGATIVE_AGE"
    return "ADMIT" if elapsed+int(a["uncertaintyNs"])+int(b["uncertaintyNs"])<=int(c.get("freshnessNs",budget["freshnessNs"])) else "TIME_STALE"


def canonical_document(value):
    """OAIF package canonical identity domain; no claim of authentication."""
    import hashlib
    def validate(v):
        if isinstance(v, dict):
            for k, item in v.items():
                k.encode("utf-8", errors="strict")
                validate(item)
        elif isinstance(v, list):
            for item in v:
                validate(item)
        elif type(v) is int:
            require(-(2**53-1)<=v<=2**53-1,"EP_CANONICAL_DOMAIN")
        elif isinstance(v,str):
            v.encode("utf-8",errors="strict")
        elif v is None or type(v) is bool: pass
        else: raise Refusal("EP_CANONICAL_DOMAIN")
    validate(value)
    raw=json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")
    return hashlib.sha256(raw).hexdigest()

def engineering_package(d):
    require(d["id"].startswith(d["namespace"]+"."),"EP_NAMESPACE")
    artifacts={}
    identities=set()
    def key(a):return (a["id"],a["version"],a["digest"])
    for a in d["artifacts"]:
        pair=(a["id"],a["version"])
        require(pair not in identities,"EP_DUPLICATE")
        identities.add(pair)
        doc=a["document"]
        require(doc["id"]==a["id"] and doc["version"]==a["version"],"EP_ARTIFACT_IDENTITY")
        require(canonical_document(doc)==a["digest"],"EP_DIGEST")
        require(semantic_result("module-set",doc,doc["semanticLibrary"])=="ADMIT","EP_MODULE")
        artifacts[key(a)]=a
    def resolve(a):
        k=key(a)
        require(k in artifacts,"EP_ARTIFACT_REFERENCE")
        return artifacts[k]
    graph={}
    for k,a in artifacts.items():
        edges=[key(resolve(r)) for r in a["dependsOn"]]
        require(len(set(edges))==len(edges),"EP_DUPLICATE")
        graph[k]=edges
    acyclic(graph,"EP_DEPENDENCY_CYCLE")
    passports=index(d["passports"],"EP_DUPLICATE")
    requirements=index(d["requirements"],"EP_DUPLICATE")
    assessments=index(d["assessments"],"EP_DUPLICATE")
    evidence=index(d["evidence"],"EP_DUPLICATE")
    decisions=index(d["decisions"],"EP_DUPLICATE")
    capabilities={}
    for p in passports.values():
        require(p["id"].startswith(p["organization"]+"."),"EP_NAMESPACE")
        c=p["component"]
        a=resolve(c["artifact"])
        components=a["document"].get("composition",{}).get("components",[])
        found=[x for x in components if x["id"]==c["id"] and x["version"]==c["version"]]
        require(len(found)==1,"EP_COMPONENT")
        ports=index(found[0]["ports"],"EP_PORT")
        caps=index(p["capabilities"],"EP_CAPABILITY_ID")
        capabilities[p["id"]]=caps
        for cap in caps.values():
            require(cap["port"] in ports,"EP_PORT")
            require(ports[cap["port"]]["direction"]==("out" if cap["direction"]=="provided" else "in"),"EP_DIRECTION")
        for model in p["models"]:resolve(model)
    for r in requirements.values():
        require(r["subject"] in passports,"EP_REQUIREMENT_SUBJECT")
        require(r["capability"] in capabilities[r["subject"]],"EP_REQUIREMENT_CAPABILITY")
    for a in assessments.values():
        require(a["requirement"] in requirements,"EP_ASSESSMENT_REQUIREMENT")
        r=requirements[a["requirement"]]
        require(a["subject"]==r["subject"],"EP_ASSESSMENT_SUBJECT")
        resolve(a["artifact"])
        require(a["artifact"]==passports[a["subject"]]["component"]["artifact"],"EP_ASSESSMENT_ARTIFACT")
    for e in evidence.values():
        require(e["assessment"] in assessments,"EP_EVIDENCE_ASSESSMENT")
        a=assessments[e["assessment"]]
        resolve(e["artifact"])
        require(e["artifact"]==a["artifact"],"EP_EVIDENCE_ARTIFACT")
        require(e["outcome"]==("matched" if e["observed"]==a["expected"] else "mismatched"),"EP_EVIDENCE_OUTCOME")
    for p in passports.values():
        for e in p["evidence"]:
            require(e in evidence and assessments[evidence[e]["assessment"]]["subject"]==p["id"],"EP_PASSPORT_EVIDENCE")
    for decision in decisions.values():
        require(decision["assessment"] in assessments,"EP_DECISION_EVIDENCE")
        a=assessments[decision["assessment"]]
        require(decision["subject"]==a["subject"],"EP_DECISION_SUBJECT")
        require(decision["evidence"] in evidence and evidence[decision["evidence"]]["assessment"]==a["id"],"EP_DECISION_EVIDENCE")
        e=evidence[decision["evidence"]]
        if decision["outcome"]=="accepted":
            require(decision["basis"]=="recorded-review" and e["provenance"]["basis"]=="measured" and a["expected"]==e["observed"]=="satisfied" and e["outcome"]=="matched","EP_DECISION_ACCEPTANCE")

def decimal_integer(value, low, high, code="VALUE_INTEGER"):
    import re
    require(type(value) is str and re.fullmatch(r"0|-?[1-9][0-9]{0,19}",value) is not None,code)
    n=int(value)
    require(low<=n<=high,code)
    return n

def typed_value(name,value,types,clocks):
    """Admit a finite value using iterative traversal of the admitted type graph."""
    import re
    work = [iter(((name, value),))]
    while work:
        item = next(work[-1], None)
        if item is None:
            work.pop()
            continue
        name, value = item
        if name.startswith("@"):
            require(name[1:] in types,"VALUE_TYPE")
            t=types[name[1:]]
            k=t["kind"]
            if k in {"enum","flags"}:
                n=decimal_integer(value,0,2**t["bits"]-1,"VALUE_ENUM" if k=="enum" else "VALUE_FLAGS")
                symbols=[int(x["value"]) for x in t["symbols"]]
                require(n in symbols if k=="enum" else n & ~sum(symbols)==0,"VALUE_ENUM" if k=="enum" else "VALUE_FLAGS")
            elif k=="fixed":
                decimal_integer(value,*storage_limits(t["storage"]))
            elif k=="record":
                fields={f["name"]:f for f in t["fields"]}
                require(type(value) is dict and set(value)<=set(fields) and all(f["optional"] or f["name"] in value for f in fields.values()),"VALUE_RECORD")
                work.append(iter([(fields[key]["type"], v) for key, v in value.items()]))
            elif k in {"array","sequence"}:
                require(type(value) is list and (len(value)==t["length"] if k=="array" else len(value)<=t["maxLength"]),"VALUE_LENGTH")
                work.append(iter([(t["element"], v) for v in value]))
            elif k=="optional":
                if value is not None:work.append(iter(((t["element"], value),)))
            elif k=="variant":
                alts={a["tag"]:a["type"] for a in t["alternatives"]}
                require(type(value) is dict and set(value)=={"tag","value"} and type(value["tag"]) is str and value["tag"] in alts,"VALUE_VARIANT")
                work.append(iter(((alts[value["tag"]], value["value"]),)))
            elif k=="map":
                require(type(value) is dict and len(value)<=t["maxEntries"] and all(type(key) is str and 0<len(key.encode("utf-8"))<=t["maxKeyUtf8Bytes"] for key in value),"VALUE_MAP")
                work.append(iter([(t["valueType"], v) for v in value.values()]))
            elif k=="tensor":
                from math import prod
                require(type(value) is list and len(value)==prod(t["shape"]),"VALUE_LENGTH")
                work.append(iter([(t["element"], v) for v in value]))
            elif k=="rational":
                require(type(value) is dict and set(value)=={"numerator","denominator"},"VALUE_RATIONAL")
                n=decimal_integer(value["numerator"],-S64,S64-1,"VALUE_RATIONAL")
                den=decimal_integer(value["denominator"],1,U64,"VALUE_RATIONAL")
                require(gcd(abs(n),den)==1,"VALUE_RATIONAL")
            elif k=="boundedText":
                require(type(value) is str and len(value.encode("utf-8"))<=t["maxUtf8Bytes"],"VALUE_LENGTH")
            elif k=="boundedBytes":
                require(type(value) is list and len(value)<=t["maxBytes"] and all(type(x) is int and 0<=x<=255 for x in value),"VALUE_LENGTH")
            else: raise Refusal("VALUE_TYPE")
        elif name.startswith(("int","uint")):
            decimal_integer(value,*storage_limits(name))
        elif name in {"float16","float32","float64"}:
            width,exponent,fraction_bits={"float16":(4,5,10),"float32":(8,8,23),"float64":(16,11,52)}[name]
            require(type(value) is str and re.fullmatch(r"[0-9a-f]{"+str(width)+"}",value) is not None,"VALUE_FLOAT")
            require((int(value,16)>>fraction_bits)&((1<<exponent)-1)!=(1<<exponent)-1,"VALUE_FLOAT")
        elif name=="bool":
            require(type(value) is bool,"VALUE_TYPE")
        elif name=="string":
            require(type(value) is str,"VALUE_TYPE")
            value.encode("utf-8")
        elif name=="bytes":
            require(type(value) is list and all(type(x) is int and 0<=x<=255 for x in value),"VALUE_TYPE")
        elif name=="duration":
            decimal_integer(value,-S64,S64-1)
        elif name=="timestamp":
            require(type(value) is dict and set(value)=={"clock","ticks"} and type(value["clock"]) is str and value["clock"] in clocks,"VALUE_CLOCK")
            decimal_integer(value["ticks"],-S64,S64-1,"VALUE_CLOCK")
        else: raise Refusal("VALUE_TYPE")

def value_document(d):
    lib=d["semanticLibrary"]
    library(lib)
    types=library_tables(lib)[3]
    clocks={}
    if "timing" in d:
        timing(d["timing"])
        clocks=index(d["timing"]["clocks"],"TIME_DUPLICATE")
    for e in index(d["entries"],"VALUE_DUPLICATE").values():
        typed_value(e["type"],e["value"],types,clocks)

def measurement_document(d):
    library(d["semanticLibrary"])
    timing(d["timing"])
    units,quantities,frames,_=library_tables(d["semanticLibrary"])
    observations=index(d["timing"]["observations"],"TIME_DUPLICATE")
    def checked(x,unsigned=False):
        n,den=int(x["numerator"]),int(x["denominator"])
        require((0<=n<=U64 if unsigned else -S64<=n<S64) and 0<den<=U64,"MEAS_BOUND")
        require(gcd(abs(n),den)==1,"MEAS_RATIONAL")
        return Fraction(n,den)
    for m in index(d["measurements"],"MEAS_DUPLICATE").values():
        require(m["quantity"] in quantities,"MEAS_QUANTITY")
        require(m["unit"] in units,"MEAS_UNIT")
        q,u=quantities[m["quantity"]],units[m["unit"]]
        require(q["dimension"]==u["dimension"],"MEAS_DIMENSION")
        require(m["referenceFrame"] is None or m["referenceFrame"] in frames,"MEAS_FRAME")
        require(m["observation"] in observations,"MEAS_OBSERVATION")
        if m["quality"]=="unavailable":continue
        v,cv=checked(m["value"]),checked(m["canonicalValue"])
        u1,u2=checked(m["absoluteUncertainty"],True),checked(m["canonicalUncertainty"],True)
        require(cv==v*fraction(u["scale"])+fraction(u["offset"]),"MEAS_CANONICAL_VALUE")
        require(u2==u1*fraction(u["scale"]),"MEAS_CANONICAL_UNCERTAINTY")

def domain_catalog(d):
    libs=index(d["libraries"],"DOMAIN_LIBRARY_ID")
    identities=set(); tables={}
    for alias, item in libs.items():
        doc=item["document"]
        ident=(doc["library"],doc["version"])
        require(ident not in identities,"DOMAIN_LIBRARY_ID");identities.add(ident)
        library(doc)
        require(canonical_document(doc)==item["digest"],"DOMAIN_LIBRARY_DIGEST")
        tables[alias]=library_tables(doc)
    def member(r, table):
        require(r["library"] in tables,"DOMAIN_REFERENCE")
        entries=tables[r["library"]][table]
        require(r["member"] in entries,"DOMAIN_REFERENCE")
        return entries[r["member"]]
    all_tables={key:index(d[key],"DOMAIN_DUPLICATE") for key in ("records","transforms","nodes","connections","joints","resources","allocations","models","mappings","transformTrials","exchangeTrials")}
    for row in all_tables["records"].values():
        fields=index(row["fields"],"DOMAIN_RECORD")
        require(set(row["value"])==set(fields),"DOMAIN_RECORD")
        for key,f in fields.items():
            r=f["type"];member(r,3)
            typed_value("@"+r["member"],row["value"][key],tables[r["library"]][3],{})
    for t in all_tables["transforms"].values():
        src=member(t["from"],2); dst=member(t["to"],2); unit=member(t["unit"],0)
        n=len(src["axes"])
        require(t["from"]!=t["to"] and n==len(dst["axes"]) and sorted(abs(i) for i in t["axisMap"])==list(range(1,n+1)) and len(t["translation"])==n,"DOMAIN_TRANSFORM")
        require(unit["dimension"]==[1,0,0,0,0,0,0] and fraction(unit["scale"])==1 and fraction(unit["offset"])==0,"DOMAIN_TRANSFORM")
        for x in t["translation"]:ratio(x,signed=True)
    nodes=all_tables["nodes"]
    for row in all_tables["connections"].values():
        for end in (row["from"],row["to"]):
            require(end["node"] in nodes and end["port"] in nodes[end["node"]]["ports"],"DOMAIN_TOPOLOGY")
        require(row["from"]["node"]!=row["to"]["node"],"DOMAIN_TOPOLOGY")
    parents={}
    for joint in all_tables["joints"].values():
        p,c=joint["parent"],joint["child"]
        require(p in nodes and c in nodes and p!=c and c not in parents,"DOMAIN_JOINT")
        parents[c]=p
    acyclic({key:[value] for key,value in parents.items()},"DOMAIN_JOINT")
    resources=all_tables["resources"]; assigned={key:[0,0] for key in resources}
    def capacity(v):return decimal_integer(v,1,U64,"DOMAIN_CAPACITY")
    for row in resources.values():
        require(row["node"] in nodes and nodes[row["node"]]["kind"]=="compute","DOMAIN_RESOURCE")
        capacity(row["memoryBytes"])
    for row in all_tables["allocations"].values():
        require(row["resource"] in resources,"DOMAIN_CAPACITY")
        used=assigned[row["resource"]]
        used[0]+=row["slots"];used[1]+=capacity(row["memoryBytes"])
    for key, used in assigned.items():
        row=resources[key]
        require(used[0]<=row["slots"] and used[1]<=capacity(row["memoryBytes"]),"DOMAIN_CAPACITY")
    for row in all_tables["models"].values():
        member(row["input"],3);member(row["output"],3)
        require(row["state"]!="evaluated" or "evidence" in row,"DOMAIN_MODEL")
    for row in all_tables["mappings"].values():member(row["source"],3)
    for trial in all_tables["transformTrials"].values():
        require(trial["transform"] in all_tables["transforms"],"DOMAIN_TRANSFORM_TRIAL")
        t=all_tables["transforms"][trial["transform"]];n=len(t["axisMap"])
        require(len(trial["input"])==len(trial["output"])==n,"DOMAIN_TRANSFORM_TRIAL")
        src=[ratio(x,signed=True) for x in trial["input"]]
        dst=[ratio(x,signed=True) for x in trial["output"]]
        required=[(1 if axis>0 else -1)*src[abs(axis)-1]+fraction(offset) for axis,offset in zip(t["axisMap"],t["translation"])]
        require(dst==required,"DOMAIN_TRANSFORM_RESULT")
    for trial in all_tables["exchangeTrials"].values():
        sr,tr=trial["sourceType"],trial["targetType"]
        source,target=member(sr,3),member(tr,3)
        require(source["kind"]==target["kind"]=="record","DOMAIN_EXCHANGE_TYPE")
        sf={f["name"]:f for f in source["fields"]};tf={f["name"]:f for f in target["fields"]}
        pairs=trial["fields"]
        require(len(pairs)==len(sf)==len(tf) and {p["source"] for p in pairs}==set(sf) and {p["target"] for p in pairs}==set(tf),"DOMAIN_EXCHANGE_FIELDS")
        same_library=sr["library"]==tr["library"]
        for pair in pairs:
            a,b=sf[pair["source"]],tf[pair["target"]]
            require(a["type"]==b["type"] and a["optional"]==b["optional"],"DOMAIN_EXCHANGE_TYPE")
            require(not a["type"].startswith("@") or same_library,"DOMAIN_EXCHANGE_TYPE")
            for key in ("quantity","unit","frame"):
                require((key in a)==(key in b),"DOMAIN_EXCHANGE_TYPE")
                if key in a:require(same_library and a[key]==b[key],"DOMAIN_EXCHANGE_TYPE")
        sv,tv=trial["source"],trial["target"]
        typed_value("@"+sr["member"],sv,tables[sr["library"]][3],{})
        typed_value("@"+tr["member"],tv,tables[tr["library"]][3],{})
        for pair in pairs:
            a,b=pair["source"],pair["target"]
            require((a in sv)==(b in tv) and (a not in sv or sv[a]==tv[b]),"DOMAIN_EXCHANGE_VALUE")

def boundary_checks(validator):
    """Probe the structurally allowed maximum-size graph and value traversal."""
    n = 4096
    frames = [{"id": f"frame{i}", "description": "Synthetic chain", "axes": ["x"],
               **({"parent": f"frame{i+1}"} if i < n-1 else {})} for i in range(n)]
    types = [{"id": f"type{i}", "kind": "optional",
              "element": f"@type{i+1}" if i < n-1 else "bool"} for i in range(n)]
    doc = {"format": "oaif.semantic-library/1", "library": "org.example.boundary",
           "version": "1.0.0", "units": [], "quantities": [], "frames": frames, "types": types}
    validator.validate(doc)
    library(doc)
    table = {t["id"]: t for t in types}
    typed_value("@type0", True, table, {})
    typed_value("@type0", None, table, {})
    def expect_refusal(fn, code):
        try:
            fn()
        except Refusal as exc:
            if str(exc) != code:
                raise AssertionError(f"Expected {code}, received {exc}") from exc
        else:
            raise AssertionError(f"Expected {code}, but admitted")
    expect_refusal(lambda: typed_value("@type0", "true", table, {}), "VALUE_TYPE")
    frames[-1]["parent"] = "frame0"
    expect_refusal(lambda: library(doc), "SEM_FRAME_CYCLE")
    del frames[-1]["parent"]
    types[-1]["element"] = "@type0"
    expect_refusal(lambda: library(doc), "SEM_TYPE_CYCLE")
    types[-1]["element"] = "bool"
    return {"graphSize": n, "validFrameAndTypeChains": "ADMIT",
            "deepOptionalValue": "ADMIT", "nullOptionalValue": "ADMIT",
            "invalidDeepValue": "VALUE_TYPE", "frameCycle": "SEM_FRAME_CYCLE",
            "typeCycle": "SEM_TYPE_CYCLE"}


def check(root):
    folder = root / "contract"
    manifest = read(root / "release.json")
    import re
    if manifest["versionSource"] != "VERSION":
        raise AssertionError("Invalid release identity source")
    version_text=(root / "VERSION").read_text(encoding="utf-8")
    if re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\n",version_text) is None:
        raise AssertionError("Noncanonical product release identity")
    version=version_text[:-1]
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*")
              if p.is_file() and ".git" not in p.relative_to(root).parts}
    if actual != set(manifest["artifacts"]):
        raise AssertionError(f"Inventory mismatch: {actual ^ set(manifest['artifacts'])}")
    for path in actual - {"VERSION"}:
        if version in (root / path).read_text(encoding="utf-8"):
            raise AssertionError(f"Duplicate product release identity in {path}")
    expected_roles={"normative","informative","conformance","traceability","repository-control","release-identity","legal"}
    for path,role in manifest["artifacts"].items():
        if role not in expected_roles:raise AssertionError("Unknown inventory role: "+path)
        if path.startswith("contract/"):
            expected_role=("traceability" if path=="contract/trace.json" else
                           "conformance" if path.endswith((".cases.json",".values.json")) else
                           "informative" if path.endswith(".example.json") else
                           "normative" if path.endswith((".md",".schema.json")) else None)
            if role!=expected_role:raise AssertionError("Contract inventory classification mismatch: "+path)
        elif role in {"normative","informative","conformance","traceability"}:
            raise AssertionError("Contract artifact outside contract directory: "+path)
    if manifest["artifacts"].get("VERSION")!="release-identity" or sum(role=="release-identity" for role in manifest["artifacts"].values())!=1:
        raise AssertionError("Product version inventory role must be unique")
    docs = {name: read(folder / (name + ".schema.json")) for name in set(CORPORA.values())}
    for schema in docs.values():
        Draft202012Validator.check_schema(schema)
    schema_ids={schema["$id"]:schema for schema in docs.values()}
    if len(schema_ids)!=len(docs):raise AssertionError("Duplicate schema identities")
    def references(node, root_schema):
        if isinstance(node, dict):
            if "$ref" in node:
                reference=node["$ref"]; base,_,pointer=reference.partition("#")
                if base and base not in schema_ids:raise AssertionError("Unresolved distribution schema: "+reference)
                target=schema_ids[base] if base else root_schema
                if pointer:
                    if not pointer.startswith("/"):raise AssertionError("Unsupported schema fragment: "+reference)
                    for token in pointer[1:].split("/"):
                        token=token.replace("~1","/").replace("~0","~")
                        target=target[int(token)] if isinstance(target,list) else target[token]
                if not isinstance(target,(dict,bool)):raise AssertionError("Invalid schema reference target: "+reference)
            for value in node.values():references(value,root_schema)
        elif isinstance(node,list):
            for value in node:references(value,root_schema)
    for schema in docs.values():references(schema,schema)
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in docs.values())
    validators = {name: Draft202012Validator(schema, registry=registry) for name, schema in docs.items()}
    example_identities={}
    def check_example_identity(value):
        if isinstance(value, dict):
            if value.get("format") in {"oaif.semantic-library/1","oaif.module-set/1"}:
                key=(value["format"],value.get("library",value.get("id")),value["version"])
                digest=canonical_document(value)
                if key in example_identities and example_identities[key]!=digest:
                    raise AssertionError("Conflicting example identity: "+str(key))
                example_identities[key]=digest
            for item in value.values():check_example_identity(item)
        elif isinstance(value,list):
            for item in value:check_example_identity(item)
    for path in folder.glob("*.example.json"):check_example_identity(read(path))
    boundary = boundary_checks(validators["semantic-library"])
    statuses = []
    semantics = []
    lib = read(folder / 'semantic-library.example.json')
    library(lib)
    for corpus, schema_name in CORPORA.items():
        fixture = read(folder / (corpus + ".example.json"))
        for case in read(folder / (corpus + ".cases.json")):
            item = copy.deepcopy(fixture)
            for op in case.get("set", []):
                mutate(item, op)
            for op in case.get("remove", []):
                mutate(item, op, True)
            valid = validators[schema_name].is_valid(item)
            statuses.append((case["id"], case["expect"] != "SCHEMA", valid))
            semantics.append((case["id"],case["expect"],semantic_result(schema_name,item,lib) if valid else "SCHEMA"))
    encoding = read(folder / "encoding.cases.json")
    enc_status = [(c["id"], c["expect"], parse_text(c["text"])) for c in encoding]
    value_status=[]
    for c in read(folder/"semantic-library.values.json"):value_status.append((c["id"],c["expect"],semantic_value(c,lib)))
    clock_fixture=read(folder/"timing.example.json")
    timing(clock_fixture)
    for c in read(folder/"timing.values.json"):value_status.append((c["id"],c["expect"],timing_value(c,clock_fixture)))
    all_ids = [case["id"] for name in manifest["artifacts"]
               if name.endswith((".cases.json", ".values.json"))
               for case in read(root / name)]
    trace = read(folder / "trace.json")
    if len(all_ids) != len(set(all_ids)):
        raise AssertionError("Duplicate case IDs")
    import re
    rule_pattern=r"^\|\s*([A-Z]+-(?:R[0-9]+|IDENTITY))\s*\|"
    declared_rules={(p.name, match.group(1)) for p in folder.glob("*.md")
                    for match in re.finditer(rule_pattern,p.read_text(encoding="utf-8"),re.M)}
    traced_rules={(row["document"],row["rule"]) for row in trace}
    if traced_rules!=declared_rules or len(trace)!=len(traced_rules) or len({row["rule"] for row in trace})!=len(trace):
        raise AssertionError("Normative rule coverage or uniqueness mismatch")
    expected_cases={case["id"]:case["expect"] for name in manifest["artifacts"]
                    if name.endswith((".cases.json",".values.json")) for case in read(root/name)}
    def positive(outcome):
        return not isinstance(outcome,str) or outcome in {"ADMIT","PARSE_ADMIT"}
    for row in trace:
        outcomes=[expected_cases[x] for x in row["cases"]]
        expected_codes=sorted({x for x in outcomes if isinstance(x,str) and x not in {"ADMIT","PARSE_ADMIT"} and re.fullmatch(r"(SCHEMA|[A-Z]+(?:_[A-Z0-9]+)+)",x)})
        if row.get("codes")!=expected_codes:raise AssertionError("Trace refusal-code mismatch: "+row["rule"])
        if not any(positive(x) for x in outcomes) or all(positive(x) for x in outcomes):
            raise AssertionError("Missing accepting/refusing vector for "+row["rule"])
    for row in trace:
        if row['rule'] not in (folder / row['document']).read_text(encoding='utf-8'):
            raise AssertionError(f"Missing normative rule {row['rule']}")
        if 'schema' in row:
            node=read(folder / row['schemaFile'])
            for token in row['schema'][1:].split('/'):
                token=token.replace('~1','/').replace('~0','~')
                node=node[int(token)] if isinstance(node,list) else node[token]
    if set(all_ids) != {case for row in trace for case in row["cases"]}:
        raise AssertionError("Trace coverage mismatch")
    failures = [identifier for identifier, expected, actual in statuses+enc_status+semantics+value_status if expected != actual]
    report = {"productVersion": version, "inventoryFiles": len(manifest["artifacts"]),
              "structuralCases": len(statuses), "structuralMatches": sum(e == a for _, e, a in statuses),
              "encodingCases": len(enc_status), "encodingMatches": sum(e == a for _, e, a in enc_status),
              "traceableCases": len(all_ids), "rules": len(trace), "failures": failures,
              "portableDeclarationMatches":sum(e==a for _,e,a in semantics), "portableDeclarationCases":len(semantics), "valueMatches":sum(e==a for _,e,a in value_status), "valueCases":len(value_status), "semanticConformance": "PORTABLE CORPUS ONLY", "independentImplementation": "NOT EVALUATED",
              "consumerAcceptance": "NOT EVALUATED", "releaseAuthorization": "NOT EVALUATED"}
    expected=manifest["evidence"]
    corpus_counts={path:len(read(root/path)) for path in manifest["artifacts"] if path.endswith((".cases.json",".values.json"))}
    if expected.get("corpusCounts")!=corpus_counts:raise AssertionError("Manifest per-corpus counts disagree with source")
    declared_shape=(expected["structuralRegression"]["expected"],expected["semanticRegression"]["declarationCases"],expected["semanticRegression"]["valueCases"],expected["encodingRegression"]["expected"],expected["traceability"]["cases"],expected["traceability"]["rules"],expected["traceability"]["positiveAndRefusalRules"])
    actual_shape=(len(statuses),len(semantics),len(value_status),len(enc_status),len(all_ids),len(trace),len(traced_rules))
    if declared_shape!=actual_shape:raise AssertionError("Manifest declaration counts disagree with corpus")
    declared_observed=(expected["structuralRegression"]["observedMatches"],expected["semanticRegression"]["declarationMatches"],expected["semanticRegression"]["valueMatches"],expected["encodingRegression"]["observedMatches"])
    actual_observed=tuple(sum(e==a for _,e,a in rows) for rows in (statuses,semantics,value_status,enc_status))
    if any(declared is not None and declared!=actual for declared,actual in zip(declared_observed,actual_observed)):raise AssertionError("Manifest observed counts disagree with execution")
    report["positiveAndRefusalRules"]=len(traced_rules)
    report["singleProductVersionSource"]="VERSION"
    report["repositoryInventory"]="MATCHED"
    report["schemaReferenceClosure"]="MATCHED"
    report["exampleIdentities"]="MATCHED"
    report["corpusCounts"]=corpus_counts
    report["boundaryChecks"] = boundary
    print(json.dumps(report, indent=2))
    return int(bool(failures))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    raise SystemExit(check(parser.parse_args().root))
