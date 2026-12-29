"""Produce a scoped matrix. Bench evidence can never grant production approval."""
from pathlib import Path
import json
import os
import re
from check import digest, read, require, index

root = Path('edition6')
e = Path('evidence')
work = index(read(root/'work.json'),'id')
vehicle = read(root/'vehicle.json')
contract = digest(vehicle['contract'])
sample, wire, ota = [read(e/f'{k}.json') for k in ('measurement','wire','lifecycle')]
require(wire['contract']==contract and sample['value']==wire['speed_kmh'] and
        sample['unit']==vehicle['contract']['members'][0]['unit'] and
        sample['path']==vehicle['mapping'][0]['selector'],'BINDING')
ros = json.loads((e/'ros.log').read_text().strip().splitlines()[-1])
require(ros['samples']>=3 and ros['kmh']==sample['value'] and ros['cdr']==wire['cdr'],'ROS')
# A transcript whose rollbacks restored nothing still carries a 'restored' key, so key membership
# cannot be the gate. lifecycle.py returns sorted(inventory) only after
# require((inventory,state)==snapshot,'ROLLBACK'), so a faithful transcript restores exactly the
# inventory the bundle declared before the update, and its visited log ends at the cohort it stopped
# on. Both halves are re-checked against the transcript here rather than trusted from the live loop.
pristine = sorted(vehicle['inventory'][0]['installed'])
require(len(ota['campaigns'])==4 and all(x['restored']==pristine and x['visited'] and
        x['visited'][-1]==x['stopped'] for x in ota['campaigns'][1:]),'TRIALS')
refs = {k:(e/k).read_text().strip() for k in ('subject','verifier','vss','up-spec','broker','ros-image')}
require(refs['subject']==os.environ['GITHUB_SHA'],'REVISION')
require(all(re.fullmatch('[0-9a-f]{40}',v) for k,v in refs.items() if k!='ros-image'),'PIN')
require(re.fullmatch(r'.+@sha256:[0-9a-f]{64}',refs['ros-image']),'ROS_PIN')
matrix = {
    'subject':refs, 'contract':contract, 'run':os.environ['GITHUB_RUN_ID'],
    'attempt':os.environ['GITHUB_RUN_ATTEMPT'], 'authorization':'none',
    'results':{}, 'transcripts':{}
}
for p in sorted(e.glob('*.json')):
    if p.name!='matrix.json':
        matrix['transcripts'][p.name]=digest(read(p))
matrix['transcripts']['ros.log']=digest(ros)
for key,item in work.items():
    require(item['status']=='profile-implemented' and item['externalEvidence']=='unassessed','CLAIM')
    matrix['results'][key]={'rule':item['rule'],'declaration':'pass',
                            'demonstrations':item['bench'],'external':'unassessed',
                            'remaining':item['remaining']}
require(len(matrix['results'])==75,'COVERAGE')
(e/'matrix.json').write_text(json.dumps(matrix,sort_keys=True,indent=2)+'\n')
print('Recorded 75 scoped results. No release authorization.')
