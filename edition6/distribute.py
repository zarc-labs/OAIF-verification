"""Build the edition-only review archive from tracked blobs. No publication."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import posixpath
import re
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from check import read, require, index, digest

e=Path('evidence')
candidate=read(e/'candidate.json')
release=read('edition6/release.json')
version=release['version']
subject=candidate['revision']
require(subject==os.environ['GITHUB_SHA'] and digest(release)==candidate['manifest'],'REVISION')
inventory=index(candidate['artifacts'],'path')
paths=sorted(set(release['artifacts']) | set(release['distribution']))
require(len(paths)==len(release['artifacts'])+len(release['distribution']),'DUPLICATE_PATH')
require(set(release['distribution'])=={'LICENSE','NOTICE','README.md','VERSION','RELEASE_CHECKLIST.md','RELEASE_NOTES.md','examples/temperature.json'},'SCOPE')
data={}
for path in paths:
    require(path in inventory and inventory[path]['mode']=='100644','UNTRACKED')
    raw=Path(path).read_bytes()
    require(sha256(raw).hexdigest()==inventory[path]['sha256'],'CONTENT_'+path)
    data[path]=raw
    if path.endswith('.md'):
        for link in re.findall(r'\]\(([^)]+)\)',raw.decode()):
            if link.startswith(('https://','#')):
                continue
            target=posixpath.normpath(posixpath.join(posixpath.dirname(path),link.split('#')[0]))
            require(target in paths,'BROKEN_LINK_'+target)

cases=index(read('edition6/cases.json'),'id')
actual=index(read(e/'vectors.json'),'id')
require(cases.keys()==actual.keys() and all(actual[k]['observed']==v['expect'] for k,v in cases.items()),'RESULTS')
matrix=read(e/'matrix.json')
require(matrix['subject']['subject']==subject and matrix['authorization']=='none','MATRIX')
require(read(e/'result.json')['specification']==subject,'RESULT')
require(set(read('edition6/provenance.json')['references'])==set(release['dependencies']),'PROVENANCE')
for key,entry in read('edition6/provenance.json')['references'].items():
    require(entry['revision']==release['dependencies'][key],'PROVENANCE_PIN')
data['SHA256SUMS']=''.join(sha256(raw).hexdigest()+'  '+p+'\n' for p,raw in data.items()).encode()
prefix='OAIF-'+version+'/'


def build():
    buffer=BytesIO()
    with ZipFile(buffer,'w',compression=ZIP_STORED) as archive:
        for path,raw in sorted(data.items()):
            entry=ZipInfo(prefix+path,date_time=(1980,1,1,0,0,0))
            entry.create_system=3
            entry.external_attr=0o100644<<16
            archive.writestr(entry,raw)
    return buffer.getvalue()


blob=build()
require(blob==build(),'REPRODUCIBILITY')
with ZipFile(BytesIO(blob)) as archive:
    require(archive.testzip() is None and len(archive.namelist())==len(data),'ARCHIVE')
    for path,raw in data.items():
        require(archive.read(prefix+path)==raw,'ROUNDTRIP')
filename='OAIF-'+version+'.zip'
(e/filename).write_bytes(blob)
checksum=sha256(blob).hexdigest()
(e/(filename+'.sha256')).write_text(checksum+'  '+filename+'\n')
binding=dict(repository=os.environ['GITHUB_REPOSITORY'],revision=subject,
             verifier=release['dependencies']['verifier'],tag=release['proposedTag'],
             version=version,event=candidate['event'],ref=candidate['ref'],run=candidate['run'],
             attempt=candidate['attempt'],archive=filename,sha256=checksum)
packet=dict(subject=binding,publication='blocked',eligibleForFinalReview=(
    candidate['event']=='push' and candidate['ref']=='refs/heads/main'),
    independentReview=[],rights=None,owner=None,unresolvedObjections=[])
(e/'review-request.json').write_text(json.dumps(packet,indent=2)+'\n')
(e/'SHA256SUMS').write_text(''.join(sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n'
    for p in sorted(e.iterdir()) if p.is_file() and p.name!='SHA256SUMS'))
print('Rebuilt twice and compared',len(paths),'files',filename,checksum)
