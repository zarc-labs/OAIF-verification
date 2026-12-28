"""Wire examples for an isolated bench. No live vehicle communication."""
import json
import struct
import subprocess
import sys
from pathlib import Path
from uprotocol.v1.umessage_pb2 import UMessage
from uprotocol.v1.uattributes_pb2 import UMESSAGE_TYPE_PUBLISH, UPRIORITY_CS1
from check import read, require, digest

root = Path(sys.argv[1])
p = read(root/'profile.json')
contract = read(root/'vehicle.json')['contract']
require(digest(contract)==p['OA-73']['contract'], 'SUBJECT')
value = p['OA-69']['sample']/100
frame = struct.pack('>HHIHHBBBBf',0x1234,0x8001,12,0,1,1,1,2,0,value)
require(frame[-4:].hex()==p['OA-70']['hex'], 'PAYLOAD')


def bridge(data):
    return subprocess.run(['node',str(Path(__file__).with_name('consumer.mjs'))],
                          input=data,capture_output=True,timeout=10)


reply = bridge(frame)
require(reply.returncode==0 and reply.stdout[:4]==bytes.fromhex('00010000'),'CDR')
require(struct.unpack('<f',reply.stdout[4:])[0]==value,'ROUND_TRIP')
for invalid in (frame[:-1],frame[:7]+bytes([13])+frame[8:],
                frame[:14]+bytes([0])+frame[15:],frame[:-4]+bytes.fromhex('7fc00000')):
    require(bridge(invalid).returncode!=0,'BAD_FRAME_ACCEPTED')

msg = UMessage()
a = msg.attributes
a.id.msb = 0x0190123456787123
a.id.lsb = 0x8000000000000001
a.type = UMESSAGE_TYPE_PUBLISH
a.priority = UPRIORITY_CS1
a.source.authority_name = 'bench'
a.source.ue_type_id = 0x1234
a.source.ue_instance_id = 1
a.source.ue_version_major = 1
a.source.resource_id = 0x8001
msg.payload = frame[16:]
wire = msg.SerializeToString(deterministic=True)


def decode(payload):
    item = UMessage.FromString(payload)
    require(item.attributes==a and item.HasField('payload') and len(item.payload)==4,'ENVELOPE')
    return struct.unpack('>f',item.payload)[0]


require(decode(wire)==value,'UPROTOCOL')
wrong = UMessage.FromString(wire)
wrong.attributes.source.resource_id = 1
try:
    decode(wrong.SerializeToString())
except ValueError as exc:
    require(str(exc)=='ENVELOPE','UNEXPECTED')
else:
    raise ValueError('WRONG_TOPIC')
print(json.dumps({'contract':digest(contract),'someip':frame.hex(),'cdr':reply.stdout.hex(),
                  'uprotocol':wire.hex(),'speed_kmh':value,'negative_cases':5},sort_keys=True))
