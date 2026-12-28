"""Round-trip migration, compatibility reports and an in-memory update rehearsal."""
from copy import deepcopy
from pathlib import Path
import json
import sys

from jsonschema import Draft202012Validator
from check import read, require, digest, validate, compare, index


def migrate(source, meanings):
    require(set(source)=={'format','id','version','description','members'} and
            source['format']=='oaif/3.0.0' and set(meanings)==set(source['members']), 'LEGACY')
    members = []
    for name,item in source['members'].items():
        require(set(item)=={'kind','type','access','unit','range'} and
                item['kind']=='property' and item['access']=='read' and item['type']=='float32','UNMAPPED')
        members.append(dict(item,name=name,meaning=meanings[name]))
    return {'format':'oaif/6.0.0-dev','contract':{'id':source['id'],'version':source['version'],
             'description':source['description'],'members':members}}


def restore(new, meanings):
    require(set(new)=={'format','contract'} and new['format']=='oaif/6.0.0-dev','EXTRA')
    old = deepcopy(new['contract'])
    members = old.pop('members')
    old['members'] = {}
    for m in members:
        name = m.pop('name')
        require(name not in old['members'] and m.pop('meaning')==meanings.get(name),'SEMANTICS')
        old['members'][name] = m
    old['format'] = 'oaif/3.0.0'
    require(migrate(old,meanings)==new,'LOSS')
    return old


def report(old,new):
    a,b = [index(x['contract']['members'],'name') for x in (old,new)]
    return dict(before=digest(old),after=digest(new),memberCompatibility=compare(old,new),
                removed=sorted(a.keys()-b.keys()),added=sorted(b.keys()-a.keys()),
                changed={k:sorted(f for f in a[k].keys()|b[k].keys() if a[k].get(f)!=b[k].get(f))
                         for k in sorted(a.keys()&b.keys()) if a[k]!=b[k]},
                changedSections=sorted(k for k in old.keys()|new.keys() if k!='contract' and old.get(k)!=new.get(k)))


def rehearse(b,p,failed):
    u = b['update'][0]
    m = p['OA-41']
    inventory = set(b['inventory'][0]['installed'])
    state = dict(zip(m['source'],m['values'],strict=True))
    snapshot = (inventory.copy(),state.copy())
    log = []
    for cohort in p['OA-39']['cohorts']:
        if not log:
            inventory.remove(u['from'])
            inventory.add(u['to'])
            state = {new:state[old] for old,new in zip(m['source'],m['destination'],strict=True)}
        log.append(cohort)
        if cohort==failed:
            inverse = dict(zip(m['destination'],m['source'],strict=True))
            state = {inverse[k]:v for k,v in state.items()}
            inventory.remove(u['to'])
            inventory.add(u['from'])
            require((inventory,state)==snapshot,'ROLLBACK')
            return {'stopped':cohort,'visited':log,'restored':sorted(inventory),'state':state}
    require(inventory==set(p['OA-37']['order']) and list(state.values())==m['migrated'],'INSTALL')
    return {'installed':sorted(inventory),'visited':log,'state':state}


def main(root, *args):
    root = Path(root)
    schema = Draft202012Validator(read(root/'bundle.schema.json'))
    leaves = read(root/'example-leaves.json')
    def checked(b):
        validate(b,schema,leaves)
        return b
    if args:
        command,left,right = args
        a,b = read(left),read(right)
        if command=='migrate':
            result = checked(migrate(a,b))
        elif command=='restore':
            result = restore(checked(a),b)
        elif command=='diff':
            result = report(checked(a),checked(b))
        else:
            raise ValueError('COMMAND')
        print(json.dumps(result,sort_keys=True))
        return
    source = read(root.parent/'examples/temperature.json')
    meanings = {'temperature':'cabin-air-temperature'}
    new = checked(migrate(source,meanings))
    require(restore(new,meanings)==source,'ROUNDTRIP')
    changed = deepcopy(new)
    changed['contract']['members'][0]['range'][1] = '80'
    delta = report(new,checked(changed))
    require(delta['memberCompatibility']=='BREAKING' and delta['changed']=={'temperature':['range']},'DIFF')
    extra = deepcopy(source)
    extra['members']['temperature']['deadline_ns'] = 1
    try:
        migrate(extra,meanings)
    except ValueError as exc:
        require(str(exc)=='UNMAPPED','UNEXPECTED')
    else:
        raise ValueError('SILENT_LOSS')
    b = checked(read(root/'vehicle.json'))
    p = read(root/'profile.json')
    trials = [rehearse(b,p,n) for n in [None]+p['OA-39']['cohorts']]
    require([len(t['visited']) for t in trials]==[3,1,2,3],'STAGING')
    print(json.dumps({'migration':digest(new),'diff':delta,'campaigns':trials},sort_keys=True))


if __name__=='__main__':
    main(*sys.argv[1:])
