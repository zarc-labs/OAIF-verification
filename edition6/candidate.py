"""Candidate inventory and scope checks. No publication or release credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from check import index, read, require, digest


def git(*args):
    return subprocess.check_output(['git', *args]).decode().strip()


root = Path('edition6')
manifest = read(root/'release.json')
schema = read(root/'bundle.schema.json')
cases = index(read(root/'cases.json'),'id')
trace = index(read(root/'trace.json'),'id')
work = index(read(root/'work.json'),'id')
version=manifest['version']
band='.'.join(manifest.get('format','oaif/0.0.0').rsplit('/',1)[1].split('.')[:2])
require(version==Path('VERSION').read_text().strip() and manifest['proposedTag']=='v'+version
        and version.startswith(band+'.'),'VERSION')
require(manifest['format']==schema['properties']['format']['const']=='oaif/6.0.0','FORMAT')
require(manifest['publication']=='blocked' and set(manifest['decisions'])=={'independentReview','rights','owner'}
        and all(x=='pending' for x in manifest['decisions'].values()),'AUTHORITY')
require(set(trace)=={f'R{i:02d}' for i in range(1,56)} | {f'MAP-{i:02d}' for i in range(1,33)},'TRACE')
require(len(work)==75 and len(cases)>=211,'CORPUS')
for k,row in trace.items():
    pointer=schema
    for part in row['schema'][1:].split('/'):
        pointer=pointer[int(part)] if isinstance(pointer,list) else pointer[part]
    if k.startswith('MAP-'):
        require(pointer['id']==k and pointer['target']==row['title'],'TARGET')
    outcomes={cases[case]['expect']=='PASS' for case in row['examples']}
    require(outcomes=={True,False},k)
pins=manifest['dependencies']
for folder,sha in pins.items():
    require(git('-C',folder,'rev-parse','HEAD')==sha,'PIN_'+folder)
revision=git('rev-parse','HEAD')
require(revision==os.environ['GITHUB_SHA'],'EVENT')
inventory=[]
for item in git('ls-tree','-r','-z','HEAD').strip(chr(0)).split(chr(0)):
    meta,path=item.split(chr(9),1)
    mode,kind,oid=meta.split()
    require(kind=='blob' and mode=='100644','UNSUPPORTED_MODE_'+path)
    data=subprocess.check_output(['git','cat-file','blob',oid])
    require(Path(path).read_bytes()==data, 'WORKTREE_'+path)
    if path.startswith('edition6/'):
        require(path in manifest['artifacts'],'UNCLASSIFIED_'+path)
        require(path.endswith(('.md','.json')),'EXECUTABLE_'+path)
        if path.endswith('.json'):
            digest(read(path))
    inventory.append(dict(path=path,mode=mode,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
paths={entry['path'] for entry in inventory}
require(set(manifest['artifacts'])=={p for p in paths if p.startswith('edition6/')},'INVENTORY')
for case in cases.values():
    require('edition6/'+case['example'] in paths,'MISSING_VECTOR_SOURCE')
report=dict(revision=revision,event=os.environ['GITHUB_EVENT_NAME'],ref=os.environ['GITHUB_REF'],manifest=digest(manifest),dependencies=pins,artifacts=inventory,
            run=os.environ['GITHUB_RUN_ID'],attempt=os.environ['GITHUB_RUN_ATTEMPT'],
            counts=dict(vectors=len(cases),trace=len(trace),work=len(work)),publication='blocked')
Path('evidence/candidate.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
print(report['counts'], 'candidate inventory checked',len(inventory))
