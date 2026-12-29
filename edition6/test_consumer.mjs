// SPDX-License-Identifier: Apache-2.0
// Framing guards for the bench notification reader, run without the edition-six Python
// dependencies. consumer.mjs is only ever called by wire.py, which needs uprotocol, a
// provisioned bench root and the pip environment, so nothing else executes these 17 lines.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const reader = fileURLToPath(new URL('./consumer.mjs', import.meta.url));

// The producer layout wire.py uses: struct.pack('>HHIHHBBBBf',0x1234,0x8001,12,0,1,1,1,2,0,value)
function notify(value = 42) {
  const out = Buffer.alloc(20);
  out.writeUInt16BE(0x1234, 0);
  out.writeUInt16BE(0x8001, 2);
  out.writeUInt32BE(12, 4);
  out.writeUInt16BE(0, 8);
  out.writeUInt16BE(1, 10);
  out.writeUInt8(1, 12);
  out.writeUInt8(1, 13);
  out.writeUInt8(2, 14);
  out.writeUInt8(0, 15);
  out.writeFloatBE(value, 16);
  return out;
}

function withBytes(source, offset, hex) {
  const out = Buffer.from(source);
  Buffer.from(hex, 'hex').copy(out, offset);
  return out;
}

function bridge(input) {
  const run = spawnSync(process.execPath, [reader], { input });
  assert.equal(run.signal, null, `the reader was killed by ${run.signal}`);
  assert.notEqual(run.status, null, `the reader could not be started: ${run.error}`);
  return { code: run.status, out: run.stdout, err: run.stderr.toString('utf8') };
}

const accepted = bridge(notify());
assert.equal(accepted.code, 0, `the conforming notification was refused: ${accepted.err}`);
assert.equal(accepted.err, '', `the conforming notification was noisy: ${accepted.err}`);
// The exact CDR body wire.py requires: 4-byte encapsulation header then the little-endian float.
assert.equal(accepted.out.toString('hex'), '0001000000002842');

let values = 0;
for (const value of [0, 0.5, 42, 88.25, -13.5, 2 ** 24, -(2 ** 12)]) {
  const run = bridge(notify(value));
  assert.equal(run.code, 0, `${value} was refused: ${run.err}`);
  assert.equal(run.out.length, 8, `${value} produced a ${run.out.length}-byte reply`);
  assert.equal(run.out.readUInt16BE(0), 1, `${value} lost the encapsulation flag`);
  assert.deepEqual([...run.out.subarray(2, 4)], [0, 0], `${value} changed the CDR padding`);
  assert.equal(run.out.readFloatLE(4), value, `${value} did not survive the reader`);
  values += 1;
}

const padded = withBytes(Buffer.concat([notify(), Buffer.alloc(4)]), 4, '00000010');
const refusals = {
  'empty input': Buffer.alloc(0),
  'one byte short': notify().subarray(0, 19),
  'one byte long': Buffer.concat([notify(), Buffer.from([0])]),
  // Only the fixed 20-byte rule rejects this one: every other field stays self-consistent.
  'length field consistent with a padded frame': padded,
  'wrong service id': withBytes(notify(), 0, '1235'),
  'wrong method id': withBytes(notify(), 2, '8002'),
  'length field above the frame': withBytes(notify(), 4, '0000000d'),
  'length field below the frame': withBytes(notify(), 4, '00000008'),
  'nonzero client id': withBytes(notify(), 8, '0001'),
  'zero session id': withBytes(notify(), 10, '0000'),
  'wrong protocol version': withBytes(notify(), 12, '00'),
  'wrong interface version': withBytes(notify(), 13, '00'),
  'request instead of notification': withBytes(notify(), 14, '01'),
  'nonzero return code': withBytes(notify(), 15, '01'),
  'NaN payload': withBytes(notify(), 16, '7fc00000'),
  'infinite payload': withBytes(notify(), 16, '7f800000'),
};

let refused = 0;
for (const [name, input] of Object.entries(refusals)) {
  const run = bridge(input);
  assert.equal(run.code, 1, `${name} was accepted by the reader`);
  assert.equal(run.out.length, 0, `${name} produced output before being refused`);
  refused += 1;
}

console.log(`1 accepted frame, ${values} exact round trips and ${refused} refusals passed. `
  + 'Bench wire representation only; not a uProtocol or vehicle conformance result.');
