// Independent Node reader for the bench notification subset. No network access.
import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
const frame = readFileSync(0);
assert.equal(frame.length,20);
assert.equal(frame.readUInt16BE(0),0x1234);
assert.equal(frame.readUInt16BE(2),0x8001);
assert.equal(frame.readUInt32BE(4),frame.length-8);
assert.equal(frame.readUInt16BE(8),0);
assert.ok(frame.readUInt16BE(10)>0);
assert.deepEqual([...frame.subarray(12,16)],[1,1,2,0]);
const speed = frame.readFloatBE(16);
assert.ok(Number.isFinite(speed));
const cdr = Buffer.alloc(8);
cdr.writeUInt16BE(1,0);
cdr.writeFloatLE(speed,4);
process.stdout.write(cdr);
