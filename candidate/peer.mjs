// SPDX-License-Identifier: Apache-2.0
// Independently selected boundary vectors for the pinned temperature fixture.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { declaration, validateObservation } from './generated.mjs';

const read = name => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
assert.deepEqual(declaration, read('temperature.json'));
assert.deepEqual(read('canonical.json'), declaration);
for (const value of ['-40', '-1/2', '0', '85']) {
  const decoded = JSON.parse(JSON.stringify(value));
  assert.equal(validateObservation('temperature', decoded), value);
}
for (const value of ['-41', '86', '2/4', '1/0', 0, null]) {
  assert.throws(() => validateObservation('temperature', value));
}
assert.throws(() => validateObservation('unknown', '0'));
console.log('4 round trips and 7 refusals passed. Representation only.');
