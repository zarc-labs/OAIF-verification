"""Portable result validation. Checks references and structure, never reviewer authority."""
import json
from pathlib import Path
import sys
from copy import deepcopy
from jsonschema import Draft202012Validator
from check import read, digest, require, validate, index


def assess(root, report, bundle, directory):
    s = read(root/'result.schema.json')
    Draft202012Validator.check_schema(s)
    require(Draft202012Validator(s).is_valid(report),'RESULT_SCHEMA')
    require(report['contract']==digest(bundle['contract']) and report['bundle']==digest(bundle),'SUBJECT')
    require(set(report['profiles'])==set(bundle.get('profiles',[]))|{'core'},'PROFILES')
    checks=index(report['checks'],'id')
    if report['outcome']=='pass':
        require(all(r['expected']==r['observed'] for r in checks.values()),'MISMATCH')
        validate(bundle,Draft202012Validator(read(root/'bundle.schema.json')),read(root/'example-leaves.json'))
    for evidence in report['evidence']:
        path=(directory/evidence['path']).resolve()
        require(path.is_relative_to(directory.resolve()) and path.is_file(),'EVIDENCE_PATH')
        require(digest(read(path))==evidence['digest'],'EVIDENCE_DIGEST')
        if evidence['kind']=='contract':
            require(evidence['digest']==report['bundle'],'CONTRACT_EVIDENCE')
    if report['level']!='L1':
        target=report['target']
        require(any(m['target']==target['name'] and m['edition']==target['edition']
                    for m in bundle.get('mapping',[])),'TARGET')
        require(target['direction']=='forward' or target['name'] in ('VSS','KUKSA'),'INVERSE')
    if report['level'] in ('L3','L4'):
        parties=report['participants']
        for field in ('organization','implementation'):
            require(len({x[field].casefold().strip() for x in parties})>=2,'INDEPENDENCE')
    if report['level']=='L4':
        review=report['review']
        require(review['subject']==report['bundle'] and
                (report['outcome']!='pass' or review['decision']=='accepted'),'REVIEW')


def main(root,*args):
    root=Path(root)
    if args:
        report,bundle,directory=args
        assess(root,read(report),read(bundle),Path(directory))
        print('Result structure and evidence references checked. Authority remains external.')
        return
    directory=Path('evidence')
    candidate=read(directory/'candidate.json')
    run_vectors(root, candidate, directory)


def run_vectors(root, candidate, directory):
    """Execute every published result vector using the actual checked-out identities."""
    directory.mkdir(parents=True, exist_ok=True)
    bundle=read(root/'speed.json')
    case=index(read(root/'cases.json'),'id')['E6-1']
    require(case['example']=='speed.json' and not case['set'],'CASE')
    try:
        validate(bundle,Draft202012Validator(read(root/'bundle.schema.json')),read(root/'example-leaves.json'))
        observation='PASS'
    except ValueError as error:
        observation=str(error)
    require(observation==case['expect']=='PASS','CORE')
    result={'format':'oaif.result/1','edition':bundle['format'],'level':'L1',
            'specification':candidate['revision'],'verifier':candidate['dependencies']['verifier'],
            'contract':digest(bundle['contract']),'bundle':digest(bundle),'profiles':['core'],
            'run':candidate['run'],'attempt':int(candidate['attempt']),'outcome':'pass',
            'checks':[{'id':'E6-1','expected':case['expect'],'observed':observation}],
            'limitations':['Core speed declaration only. No protocol or runtime qualification.'],
            'evidence':[{'kind':'contract','path':'speed.json','digest':digest(bundle)}]}
    (directory/'speed.json').write_text(json.dumps(bundle,indent=2))
    assess(root,result,bundle,directory)
    cases=index(read(root/'result-cases.json'),'id')
    require(bool(cases),'RESULT_VECTORS_EMPTY')
    rows=[]
    for case in cases.values():
        changed=deepcopy(result)
        ref=changed
        keys=case['path'].split('/')
        for key in keys[:-1]:
            ref=ref[int(key)] if isinstance(ref,list) else ref[key]
        ref[keys[-1]]=case['value']
        try:
            assess(root,changed,bundle,directory)
        except ValueError as exc:
            require(str(exc)==case['expect'],case['id']+': '+str(exc))
            rows.append({'id':case['id'],'expected':case['expect'],'observed':str(exc)})
        else:
            raise ValueError('FALSE_ACCEPT_'+case['id'])
    (directory/'result.json').write_text(json.dumps(result,indent=2))
    (directory/'result-vectors.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    print('L1 speed result and rejection cases passed')
    print(f'{len(rows)} result vectors matched')
    return rows


if __name__=='__main__':
    if len(sys.argv)==7 and sys.argv[1]=='--vectors':
        root, directory, specification, verifier, run=sys.argv[2:]
        run_vectors(Path(root), {'revision':specification,'dependencies':{'verifier':verifier},
                                 'run':run,'attempt':1}, Path(directory))
    else:
        main(*sys.argv[1:])
