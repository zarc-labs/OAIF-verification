"""Integrated profile checks on admitted OAIF bundles."""
from copy import deepcopy
from fractions import Fraction
from math import prod
from pathlib import Path
from types import SimpleNamespace
import json
import struct
import sys

from jsonschema import Draft202012Validator
from check import digest, index, read, require, validate

PROFILE = {'core': ('contract',), 'automotive': ('mapping', 'node'),
           'realtime': ('timing',), 'lifecycle': ('inventory', 'update'),
           'assurance': ('assurance',)}
GRADES = ['declared', 'reserved', 'measured', 'verified']


def distinct(items):
    return len(items) == len(set(items))


def increasing(items):
    return all(a < b for a, b in zip(items, items[1:]))


def ordered(items, edges):
    positions = {value: i for i, value in enumerate(items)}
    if not distinct(items):
        return False
    for edge in edges:
        a, sep, b = edge.partition('>')
        if not sep or a not in positions or b not in positions or positions[b] >= positions[a]:
            return False
    return True


def ranges(a, b, limit):
    return (len(a) == len(b) == 2 and max(a+b) <= limit and increasing(a)
            and increasing(b) and (a[1] <= b[0] or b[1] <= a[0]))


def trace(states, initial, allowed):
    return (len(states) >= 2 and states[0] == initial and
            all(a+':'+b in allowed for a, b in zip(states, states[1:])))


def transform(x):
    if sorted(map(abs, x.axes)) != [1, 2, 3] or not all(len(v)==3 for v in (x.point,x.offset,x.result)):
        return False
    inversions = sum(abs(a)>abs(b) for i,a in enumerate(x.axes) for b in x.axes[i+1:])
    signs = [1 if a > 0 else -1 for a in x.axes]
    return (prod(signs)*(-1)**inversions == 1 and
            [s*x.point[abs(a)-1]+t for s,a,t in zip(signs,x.axes,x.offset)] == x.result)


def reverse(b, x):
    found = [m['member'] for m in b['mapping'] if m['target']=='VSS'
             and m['selector']==x.path and m['edition']==x.edition]
    return found[0] if len(found)==1 else None


def assess(profile, b, perception, tests):
    q = {int(k[3:]): SimpleNamespace(**v) for k,v in profile.items()}
    c = b['contract']
    identity = digest(c)
    members = index(c['members'], 'name')
    version = tuple(map(int, c['version'].split('.')))
    nodes = index(b.get('node', []), 'id')
    packages = index(b.get('package', []), 'id')
    failures = []

    def record(number, valid):
        if not valid:
            failures.append(f'OA-{number:02d}')

    if q[1].member not in members:
        return ['OA-01']
    if q[11].node not in nodes:
        return ['OA-11']
    subject = members[q[1].member]
    node = nodes[q[11].node]
    placements = [r for r in b.get('deployment',[]) if r['node']==node['id']]

    def select(data, section, **conditions):
        matches = [r for r in data.get(section,[]) if all(r[k]==v for k,v in conditions.items())]
        require(len(matches)==1, 'AMBIGUOUS_OR_MISSING_'+section)
        return matches[0]

    timing = select(b,'timing',member=q[1].member)
    assurance = select(b,'assurance',member=q[1].member)
    mapping = select(b,'mapping',member=q[1].member,target='VSS')
    model = select(perception,'model')
    update = select(b,'update',node=node['id'])
    before = set(select(b,'inventory',node=node['id'])['installed'])
    target = packages[update['to']]
    post = (before-{update['from']}) | {update['to']}

    # OA-01 Minimal contract
    x = q[1]
    record(1, x.member in members and members[x.member]['access'] == 'read')

    # OA-02 Canonical representation
    x = q[2]
    record(2, x.subject == identity)

    # OA-03 Global namespaces
    x = q[3]
    record(3, any(r['namespace'] == x.prefix and r['publisher'] == x.publisher and c['id'].startswith(x.prefix+'.') for r in b.get('registry', [])))

    # OA-04 Compatibility
    x = q[4]
    record(4, version[0] == x.major and x.min_minor <= version[1] <= x.max_minor)

    # OA-05 Profiles
    x = q[5]
    record(5, set(x.required) <= set(x.available) <= {'core','automotive','realtime','lifecycle','assurance'} and 'core' in x.available and all(b.get(k) for p in x.required for k in PROFILE[p]))

    # OA-06 Extensions
    x = q[6]
    record(6, set(x.required) <= {'oaif.speed/1'} and not set(x.required).intersection(x.informational))

    # OA-07 Equivalence and loss
    x = q[7]
    record(7, not set(x.mandatory).intersection(x.loss) and x.meaning == subject['meaning'] and all(set(x.mandatory).isdisjoint(r['loss']) for r in b.get('mapping', [])))

    # OA-08 Dependencies
    x = q[8]
    record(8, ordered(x.order, x.edges))

    # OA-09 Composition
    x = q[9]
    record(9, (x.datatype,x.unit,x.meaning) == (subject['type'],subject['unit'],subject['meaning']))

    # OA-10 Edition migration
    x = q[10]
    record(10, x.source == 'oaif/3.0.0' and (x.name,x.kind,x.datatype,x.unit) == tuple(subject[k] for k in ('name','kind','type','unit')))

    # OA-11 Topology
    x = q[11]
    record(11, x.node in nodes and nodes[x.node]['zone'] == x.zone)

    # OA-12 ECU and HPC
    x = q[12]
    record(12, x.role in {'ecu','zonal','hpc'} and x.platform == node['platform'])

    # OA-13 Hardware abstraction
    x = q[13]
    record(13, x.platform == node['platform'] and set(x.required) <= set(x.available))

    # OA-14 Resource budgets
    x = q[14]
    record(14, all(sum(r[k] for r in placements)+getattr(x,k) <= node[k] for k in ('cpu','memory','bandwidth')))

    # OA-15 Accelerators
    x = q[15]
    record(15, x.kind in {'gpu','npu','dsp'} and x.requested <= x.bytes and q[57].precision in x.precision)

    # OA-16 Thermal and energy
    x = q[16]
    record(16, x.temp_mc <= x.limit_mc and x.power_mw <= x.limit_mw and x.power_mw*x.duration_ms <= 1000*x.energy_mj)

    # OA-17 Virtualization
    x = q[17]
    record(17, x.guest in x.supported and sum(r['memory'] for r in placements) <= x.memory <= node['memory'])

    # OA-18 Network paths
    x = q[18]
    record(18, x.path[0] == node['id'] and x.path[-1] == q[9].consumer and len(set(x.path)) == len(x.path) == len(x.capacity)+1 == len(x.delay_ns)+1 and min(x.capacity) >= sum(r['bandwidth'] for r in placements) and sum(x.delay_ns) <= x.budget_ns)

    # OA-19 Partitioning
    x = q[19]
    record(19, ranges(x.critical,x.normal,node['memory']))

    # OA-20 Admission
    x = q[20]
    record(20, bool(placements) and x.minimum in GRADES and all(r['contract']==identity and GRADES.index(r['evidence']) >= GRADES.index(x.minimum) for r in placements))

    # OA-21 Synchronous calls
    x = q[21]
    record(21, x.request == x.response and 0 <= x.end_ns-x.start_ns <= x.timeout_ns)

    # OA-22 Async calls
    x = q[22]
    record(22, distinct(x.submitted) and distinct(x.completed) and set(x.completed) <= set(x.submitted))

    # OA-23 Events
    x = q[23]
    record(23, x.source == node['id'] and distinct(x.ids) and len(x.ids)==len(x.sequence) and increasing(x.sequence))

    # OA-24 Streams
    x = q[24]
    record(24, increasing(x.sequence) and x.gaps == [f'{a+1}-{z-1}' for a,z in zip(x.sequence,x.sequence[1:]) if z>a+1])

    # OA-25 State
    x = q[25]
    record(25, trace(x.trace,'idle',{'idle:active','active:degraded','active:idle','degraded:idle'}))

    # OA-26 Sessions
    x = q[26]
    record(26, x.start <= x.now < x.expires and trace(x.trace,'created',{'created:open','open:paused','paused:open','open:closed','paused:closed'}))

    # OA-27 Discovery
    x = q[27]
    record(27, x.selected == max(set(x.client)&set(x.server),default=-1) and any(r['provider']==x.provider and r['member']==q[1].member and r['discovered'] for r in b.get('service',[])))

    # OA-28 Buffer ownership
    x = q[28]
    record(28, 0<x.size<=x.capacity and x.actions==['allocate','write','transfer','read','release'])

    # OA-29 Retry and cancellation
    x = q[29]
    record(29, len(set(x.keys))==1 and len(x.keys)<=x.retries+1 and x.cancelled==x.ack)

    # OA-30 Offline recovery
    x = q[30]
    record(30, len(x.replayed)==x.high-x.checkpoint and all(v==x.checkpoint+i+1 for i,v in enumerate(x.replayed)))

    # OA-31 Clock domains
    x = q[31]
    record(31, abs(x.source_ns+x.offset_ns-x.target_ns)+x.uncertainty_ns<=x.limit_ns)

    # OA-32 Timing budgets
    x = q[32]
    record(32, x.compute_ns+x.queue_ns+sum(q[18].delay_ns)+q[31].uncertainty_ns <= x.deadline_ns <= timing['deadline_ns'])

    # OA-33 Backpressure
    x = q[33]
    record(33, 0<x.capacity and x.initial<=x.capacity and x.dropped==max(0,x.initial+x.arrivals-x.capacity) and x.final==x.initial+x.arrivals-x.dropped)

    # OA-34 Degradation
    x = q[34]
    record(34, x.action == (timing['on_miss'] if x.elapsed_ns>timing['deadline_ns'] else 'deliver'))

    # OA-35 Transport preservation
    x = q[35]
    record(35, set(x.required) <= set(x.transport)|set(x.adapter))

    # OA-36 Package identity
    x = q[36]
    record(36, x.package == update['to'] and x.version==target['version'] and x.artifact==target['digest'])

    # OA-37 Dependency closure
    x = q[37]
    record(37, set(x.order)==post and ordered(x.order,[k+'>'+dep for k in post for dep in packages[k]['dependencies']]))

    # OA-38 Inventory
    x = q[38]
    record(38, distinct(x.installed) and set(x.installed)==before)

    # OA-39 Campaigns
    x = q[39]
    record(39, increasing(x.cohorts) and 0<x.cohorts[0] and x.cohorts[-1]==100 and x.passed<len(x.cohorts) and x.next==x.cohorts[x.passed] and update['healthy'] and update['consent'])

    # OA-40 Mixed versions
    x = q[40]
    record(40, set(x.pairs)=={a+'>'+z for a in before|post for z in before|post if a!=z})

    # OA-41 Migration
    x = q[41]
    record(41, x.artifact==update['migration'] and distinct(x.source) and distinct(x.destination) and len(x.source)==len(x.destination)==len(x.values) and x.values==x.migrated)

    # OA-42 Rollback
    x = q[42]
    record(42, x.artifact==update['rollback'] and distinct(x.restored) and set(x.restored)==before and x.values==q[41].values)

    # OA-43 Configuration
    x = q[43]
    record(43, x.expected==x.current and x.next==x.current+1 and x.low<=x.value<=x.high)

    # OA-44 Entitlements
    x = q[44]
    record(44, x.vehicle==q[11].vehicle and x.feature in x.grants and x.now<x.expires)

    # OA-45 Retirement
    x = q[45]
    record(45, x.package in before-post and x.retire_at>x.rollback_until)

    # OA-46 Safety trace
    x = q[46]
    record(46, x.hazard==assurance['hazard'] and x.artifact==assurance['evidence'] and x.test in tests and tests[x.test]['expect']=='STALE')

    # OA-47 Assumptions
    x = q[47]
    record(47, x.observed_ns+timing['uncertainty_ns']<=x.max_age_ns<=timing['freshness_ns'] and x.guarantee==assurance['safe_state'])

    # OA-48 Containment
    x = q[48]
    record(48, x.domain==node['zone'] and set(x.affected)=={x.domain} and x.reaction_ns<=x.bound_ns)

    # OA-49 Authorization
    x = q[49]
    record(49, x.provider==q[27].provider and x.operation==subject['access'] and q[1].member+'.'+x.operation in x.grants and any(r['member']==q[1].member and r['provider']==x.provider and r['authorized'] and not r['revoked'] for r in b['service']))

    # OA-50 Trust boundaries
    x = q[50]
    record(50, x.source==assurance['trust_boundary'] and x.destination!=x.source and x.policy==assurance['policy'])

    # OA-51 Credentials
    x = q[51]
    record(51, x.holder==q[49].provider and x.issued<=x.now<x.expires and not x.revoked)

    # OA-52 Attestation
    x = q[52]
    record(52, x.measurement==target['digest'] and 0<=q[51].now-x.issued<x.ttl)

    # OA-53 Evidence
    x = q[53]
    record(53, x.subject==identity and x.artifact==q[46].artifact and x.scope=='declaration')

    # OA-54 Privacy
    x = q[54]
    record(54, any(r['member']==q[1].member and r['purpose']==x.purpose and x.location==r['residency'] and x.age_hours<24*r['retention_days'] and (not x.export or r['export'] and r['consent']) for r in b.get('privacy',[])))

    # OA-55 Independent assurance
    x = q[55]
    record(55, x.author.casefold()!=x.reviewer.casefold() and x.reviewer==assurance['reviewer'] and x.artifact==q[53].artifact)

    # OA-56 Model contracts
    x = q[56]
    record(56, (x.model,x.runtime,x.output)==(model['model'],model['runtime'],model['member']))

    # OA-57 Tensors
    x = q[57]
    record(57, x.shape==model['shape'] and x.precision==model['precision'] and len(x.shape)==4 and x.layout=='NCHW' and prod(x.shape)*{'fp32':4,'fp16':2,'int8':1}[x.precision]==x.bytes<=q[15].requested)

    # OA-58 Provenance
    x = q[58]
    record(58, x.training==model['dataset'] and x.evaluation!=x.training)

    # OA-59 Uncertainty
    x = q[59]
    record(59, model['confidence_ppm']-x.uncertainty_ppm >= model['threshold_ppm'])

    # OA-60 Fallback
    x = q[60]
    record(60, x.score_ppm<=1000000 and x.action==(model['fallback'] if x.out_of_domain or x.score_ppm<model['threshold_ppm'] else 'emit'))

    # OA-61 Fusion
    x = q[61]
    record(61, distinct(x.sources) and len(x.sources)==len(x.timestamps_ns)>=2 and max(x.timestamps_ns)-min(x.timestamps_ns)<=x.skew_ns)

    # OA-62 Frames
    x = q[62]
    record(62, x.source==model['frame'] and x.source in q[61].sources and x.destination=='vehicle' and transform(x))

    # OA-63 Autonomy
    x = q[63]
    record(63, x.mode==('active' if x.speed<=x.limit and x.visibility_m>=x.min_visibility_m else 'fallback'))

    # OA-64 Robotics
    x = q[64]
    record(64, len(x.positions_mrad)>=2 and x.period_ms>0 and all(abs(v)<=x.limit_mrad for v in x.positions_mrad) and all(1000*abs(a-z)<=x.period_ms*x.max_mrad_s for a,z in zip(x.positions_mrad,x.positions_mrad[1:])))

    # OA-65 Digital twin
    x = q[65]
    record(65, x.unit==subject['unit'] and len(x.observed)==len(x.simulated) and all(abs(a-z)<=x.tolerance for a,z in zip(x.observed,x.simulated)))

    # OA-66 Bidirectional mappings
    x = q[66]
    record(66, reverse(b,x)==q[1].member==x.member)

    # OA-67 Fidelity
    x = q[67]
    record(67, x.classification=='conditional' and set(x.excluded)==set(mapping['loss']) and not set(x.excluded)&set(mapping['mandatory']))

    # OA-68 Conversions
    x = q[68]
    record(68, x.source==subject['unit']=='km/h' and x.destination=='m/s' and Fraction(x.input)*Fraction(5,18)==x.output and Fraction(x.output)*Fraction(18,5)==x.input)

    # OA-69 Independent tests
    x = q[69]
    record(69, x.producer!=x.consumer and x.sample==x.received)

    # OA-70 Cross-language
    x = q[70]
    record(70, x.encoding=='float32-be' and struct.pack('>f',q[69].sample/100).hex()==x.hex)

    # OA-71 Federation
    x = q[71]
    record(71, distinct(x.prefixes) and len(x.prefixes)==len(x.publishers) and [v for k,v in zip(x.prefixes,x.publishers) if c['id'].startswith(k+'.')]==[q[3].publisher] and x.revision>x.prior and any(r['revision']==x.revision and r['namespace']==q[3].prefix for r in b['registry']))

    # OA-72 Diff reports
    x = q[72]
    record(72, distinct(x.previous) and set(x.previous)-members.keys()==set(x.removed) and x.result==('BREAKING' if x.removed else 'COMPATIBLE'))

    # OA-73 Interop evidence
    x = q[73]
    record(73, x.contract==identity and x.path==q[66].path and x.wire==q[70].hex)

    # OA-74 Compatibility matrix
    x = q[74]
    record(74, x.target==mapping['target'] and x.edition==mapping['edition'] and x.direction=='property-only' and x.scope=='fixture')

    # OA-75 Governance
    x = q[75]
    record(75, x.status=='draft' and distinct(x.reviewers) and x.proposer not in x.reviewers and len(x.reviewers)>=x.quorum>=2)

    return failures


def main(root, *custom):
    root = Path(root)
    bundle = Draft202012Validator(read(root/'bundle.schema.json'))
    schema = Draft202012Validator(read(root/'profile.schema.json'))
    schema.check_schema(schema.schema)
    leaves = read(root/'example-leaves.json')
    tests = index(read(root/'cases.json'),'id')
    require(len(custom) in (0,3), 'usage: integrated.py edition6 [profile vehicle perception]')
    paths = custom or [root/f'{name}.json' for name in ('profile','vehicle','perception')]
    profile, b, perception = map(read,paths)
    for data in (b,perception):
        validate(data,bundle,leaves)
    schema.validate(profile)
    failures = assess(profile,b,perception,tests)
    require(not failures, ','.join(failures))
    print('Accepted declaration',digest(profile))
    if custom:
        return
    cases = index(read(root/'profile-cases.json'),'id')
    work = index(read(root/'work.json'),'id')
    ids = {f'OA-{i:02d}' for i in range(1,76)}
    require(ids==cases.keys()==work.keys()==profile.keys(), 'COVERAGE')
    md = (root/'PROFILE.md').read_text(encoding='utf-8')
    for key,case in cases.items():
        require(work[key]['rule'] in md and case['expect']==key, 'TRACE_'+key)
        bad = deepcopy(profile)
        bad[key][case['field']] = case['value']
        schema.validate(bad)
        require(key in assess(bad,b,perception,tests), 'FALSE_ACCEPT_'+key)
        del bad[key]
        require(not schema.is_valid(bad), 'MISSING_'+key)
    # Reordering JSON object keys must not change the digest.
    require(digest(profile)==digest(dict(reversed(list(profile.items())))), 'CANONICAL_ORDER')
    require(digest(profile)!=digest(bad), 'CANONICAL_MUTATION')
    print('75 admission rules, 75 semantic refusals, 75 missing records passed')


if __name__ == '__main__':
    main(*sys.argv[1:])
