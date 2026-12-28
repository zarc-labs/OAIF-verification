"""Semantic checks supplementing the edition 6 structural schema."""
import re
from decimal import Decimal
from math import prod, isfinite


def need(test, code):
    if not test:
        raise ValueError(code)


def names(items, field='name'):
    need(len({r[field] for r in items}) == len(items), 'DUPLICATE_ID')


def numeric(t):
    return re.fullmatch(r'u?int(8|16|32|64)|float(16|32|64)', t)


def validate_language(b, schema, members, nodes):
    c = b['contract']
    definitions = c.get('types', [])
    names(definitions)
    types = {'@'+d['name']:d for d in definitions}
    done, active = {}, set()

    def width(t):
        if not t.startswith('@'):
            need(t != 'void', 'VOID')
            if numeric(t):
                return int(re.search('[0-9]+',t)[0])//8
            return {'bool':1,'timestamp':8,'duration':8}.get(t)
        need(t in types, 'UNRESOLVED')
        need(t not in active and len(active)<64, 'RECURSION')
        if t in done:
            return done[t]
        active.add(t)
        d = types[t]
        kind = d['kind']
        size = None
        if kind in ('record','variant'):
            names(d['fields'])
            sizes = [width(f['type']) for f in d['fields']]
            if kind=='record' and None not in sizes and not any(f['optional'] for f in d['fields']):
                size = sum(sizes)
            if kind=='variant':
                need(not any(f['optional'] for f in d['fields']), 'VARIANT')
        elif kind in ('enum','flags'):
            names(d['symbols'])
            names(d['symbols'],'value')
            for symbol in d['symbols']:
                n = symbol['value']
                need(n < 2**d['bits'] and (kind!='flags' or n.bit_count()==1), 'SYMBOL')
            size = d['bits']//8
        elif kind=='fixed':
            need(re.fullmatch(r'u?int(8|16|32|64)',d['storage']), 'FIXED')
            size = width(d['storage'])
        elif kind=='map':
            need(d['key']=='string' or re.fullmatch(r'u?int(8|16|32|64)',d['key']), 'MAP_KEY')
            width(d['value'])
        elif kind!='opaque':
            base = width(d['element'])
            if kind=='tensor':
                need(numeric(d['element']) and len(d['shape'])<=8,'TENSOR')
                size = base*prod(d['shape'])
            elif kind=='array' and base is not None:
                size = base*d['bound']
        need(size is None or size<=9007199254740991, 'SIZE')
        active.remove(t)
        done[t] = size
        return size

    for t in types:
        width(t)
    for m in members.values():
        t = m['type']
        call = m.get('call')
        need((m['kind']=='operation') == bool(call), 'SIGNATURE')
        if call:
            need((call['mode']=='oneway')==(t=='void'), 'RETURN')
            need(not call['retries'] or call['idempotent'], 'RETRY')
            if t=='void':
                need(not call['errors'] and not call['cancellable'], 'ONEWAY')
            for fields in (call['inputs'],call['errors']):
                names(fields)
                for f in fields:
                    width(f['type'])
        size = 0 if t=='void' else width(t)
        if 'wire' in m:
            need(size is None or size<=m['wire']['maxBytes'], 'WIRE_SIZE')
        if 'range' in m:
            need(numeric(t),'RANGE')
            lo,hi = map(Decimal,m['range'])
            if t.startswith('float'):
                limit=Decimal({'float16':'65504','float32':'3.402823466e38','float64':'1.7976931348623157e308'}[t])
                need(-limit<=lo<=hi<=limit,'RANGE')
            else:
                signed = t.startswith('int')
                top = 2**(size*8-int(signed))
                need((-top if signed else 0)<=lo<=hi<top and lo==int(lo) and hi==int(hi),'RANGE')
        if 'flow' in m:
            flow = m['flow']
            need(m['kind'] in ('event','stream') or call and call['mode'] in ('client-stream','server-stream','duplex'), 'FLOW')
            need(flow['delivery']!='at-least-once' or flow['overflow']!='drop-oldest','LOSS')
        if call and call['mode'] in ('client-stream','server-stream','duplex'):
            need(m.get('flow',{}).get('direction')=={'client-stream':'in','server-stream':'out','duplex':'duplex'}[call['mode']], 'DIRECTION')
    if 'embedded' in b.get('profiles',[]):
        need(all('wire' in m for m in members.values()), 'EMBEDDED')
    names(b.get('extensions',[]),'id')
    for ext in b.get('extensions',[]):
        if ext['id']=='oaif.clock/1':
            need(any(r['clock']==ext['value'] for r in b.get('timing',[])), 'CLOCK')
        else:
            need(not ext['required'], 'EXTENSION')
    names(b.get('machine',[]),'member')
    for machine in b.get('machine',[]):
        states=set(machine['states'])
        seen={machine['initial']}
        keys=set()
        need(machine['member'] in members and seen<=states,'STATE')
        for r in machine['transitions']:
            pair=(r['from'],r['trigger'])
            need(pair not in keys and {r['from'],r['to']}<=states, 'TRANSITION')
            keys.add(pair)
        while True:
            more={r['to'] for r in machine['transitions'] if r['from'] in seen}-seen
            if not more:
                break
            seen.update(more)
        need(seen==states,'UNREACHABLE')
    for twin in b.get('twin',[]):
        a,z=twin['measured'],twin['simulated']
        need(twin['member'] in members and twin['unit']==members[twin['member']]['unit'] and
             len(a)==len(z) and all(isfinite(x) and isfinite(y) and abs(Decimal(str(x))-Decimal(str(y)))<=Decimal(str(twin['tolerance'])) for x,y in zip(a,z)), 'TWIN')
    names(b.get('power',[]),'node')
    for r in b.get('power',[]):
        need(r['node'] in nodes and r['powerMw']<=r['limitMw'] and r['temperatureMc']<=r['ceilingMc']
             and r['powerMw']*r['durationMs']<=1000*r['budgetMj'], 'POWER')


def projection(r,m,schema):
    target = r['target']
    row = next(v for v in schema.schema['x-oaif-mappings'] if v['target']==target)
    selector = r['selector']
    need(r['edition']==row['edition'],'EDITION')
    need(row['kind']==m['kind'],'EVENT' if target=='uProtocol' else 'KIND')
    need(row['loss'] in r['loss'],'EVENT_LOSS' if target=='uProtocol' else 'MISSING_LOSS')
    need(re.fullmatch(row['pattern'],selector),'UNKNOWN_LEAF' if row['syntax']=='leaf' else 'SELECTOR')
    if row['syntax']!='leaf':
        need(m['type']==r['datatype'],'TYPE')
    if row['syntax']=='frame-bit-width':
        frame,bit,bits=map(int,selector.split(':'))
        need(frame<=(59 if target=='LIN' else 2047) and bit+bits<=(512 if target=='CAN FD' else 64)
             and m['type']=='uint'+str(bits),'PACKING')
    if target=='Protobuf':
        need(int(selector)<2**29 and not 19000<=int(selector)<=19999 and m['type'] in
             ('bool','bytes','string','float32','float64','int32','int64','uint32','uint64'),'PROTO')
    if target in ('gRPC','OpenAPI','SOME/IP','AUTOSAR Adaptive'):
        need(m['call']['mode']=='sync','UNARY')
    if target in ('UDS','GraphQL'):
        need(m['access']=='read','READ_ONLY')
