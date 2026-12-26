// SPDX-License-Identifier: Apache-2.0
// External consumer of the exact released, generated offline representation. Not an independent
// validator, hardware campaign, transport binding, or production qualification.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = resolve(process.argv[2] ?? 'candidate');
const dialect = join(root, 'collection', 'dialect4');
const cli = join(dialect, 'cli.py');
const scratch = mkdtempSync(join(tmpdir(), 'oaif-release-peer-'));
const readJson = path => JSON.parse(readFileSync(path, 'utf8'));
const digest = value => createHash('sha256').update(value, 'utf8').digest('hex');
const fail = label => { throw new Error(label); };
const cliOut = (command, path) => {
  const run = spawnSync('python', ['-B', cli, command, path], {
    encoding: 'utf8', timeout: 20000, maxBuffer: 8 * 1024 * 1024,
  });
  if (run.error || run.status !== 0) fail(`${command} ${path}: ${run.error ?? run.stderr}`);
  return run.stdout;
};
// Python sorts Unicode scalar values, unlike default JavaScript UTF-16 ordering.
function compareScalars(a, b) {
  const x = Array.from(a, char => char.codePointAt(0));
  const y = Array.from(b, char => char.codePointAt(0));
  for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return x[i] - y[i];
  return x.length - y.length;
}
function canonical(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  return `{${Object.keys(value).sort(compareScalars).map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}`;
}
function roles(member) {
  let entries;
  switch (member.interaction) {
    case 'observation': case 'notification': entries = [['value', member.value]]; break;
    case 'sample_series': entries = [['value', member.sample]]; break;
    case 'calculation': entries = [['request', member.request], ['result', member.result]]; break;
    case 'local_action': entries = [['goal', member.goal], ['feedback', member.feedback], ['result', member.result]]; break;
    default: fail(`unknown interaction ${member.interaction}`);
  }
  return new Map([...entries, ...Object.entries(member.errors ?? {}).map(([name, type]) => [`error:${name}`, type])]);
}
function validate(module, row) {
  const member = module.interaction(row.interaction);
  if (row.role.startsWith('error:')) return module.validateValue(member.errors[row.role.slice(6)], row.value);
  switch (member.interaction) {
    case 'observation': case 'notification': return module.validateObservation(row.interaction, row.value);
    case 'sample_series': return module.validateSeriesSample(row.interaction, row.value);
    case 'calculation': return row.role === 'request' ? module.validateRequest(row.interaction, row.value) : module.validateResult(row.interaction, row.value);
    case 'local_action': return module.validateActionValue(row.interaction, row.role, row.value);
    default: fail('unsupported member');
  }
}
function checkCases(module, rows, declarationHash, format) {
  const expected = new Map();
  for (const [name, member] of Object.entries(module.declaration.interactions)) {
    for (const [role, type] of roles(member)) {
      for (const verdict of ['accept', 'reject']) expected.set(JSON.stringify([name, role, verdict]), type);
    }
  }
  const hashes = [];
  for (const row of rows) {
    const key = JSON.stringify([row.interaction, row.role, row.expected]);
    assert(expected.has(key), `unexpected or duplicate case ${key}`);
    assert.equal(row.type, expected.get(key));
    assert.equal(row.contract, module.declaration.identity);
    assert.equal(row.revision, module.declaration.revision);
    assert.equal(row.format, format);
    assert.equal(row.declaration_sha256, declarationHash);
    const keys = ['contract', 'declaration_sha256', 'expected', 'format', 'interaction', 'revision', 'role', 'type', 'value'];
    if (row.expected === 'reject') {
      keys.push('error');
      assert.equal(typeof row.error, 'string');
      assert(row.error.length > 0);
      assert.throws(() => validate(module, row), `unexpected admission ${key}`);
    } else {
      const admitted = validate(module, row);
      assert.deepEqual(admitted, row.value);
      const payload = canonical(admitted);
      assert.deepEqual(JSON.parse(payload), row.value);
      hashes.push(digest(payload));
    }
    assert.deepEqual(Object.keys(row).sort(), keys.sort());
    expected.delete(key);
  }
  assert.equal(expected.size, 0, 'missing interaction roles');
  return hashes;
}
try {
  const index = readJson(join(dialect, 'collection-index.json'));
  const listed = index.documents.map(entry => entry.projection).sort();
  const actual = readdirSync(join(dialect, 'contracts')).filter(name => name.endsWith('.json')).map(name => `contracts/${name}`).sort();
  assert.deepEqual(listed, actual, 'release inventory drift');
  assert.equal(new Set(listed).size, listed.length);
  const declarations = [...index.documents.map(entry => ({ path: entry.projection, entry })),
    { path: 'study-contract.json', corpus: 'conformance-corpus.jsonl' },
    { path: 'engineering-contract.json', corpus: 'engineering-conformance-corpus.jsonl' }];
  const identities = new Set();
  const acceptedHashes = [];
  let managedCases = 0;
  for (const [sequence, source] of declarations.entries()) {
    const path = join(dialect, source.path);
    const declarationText = cliOut('validate', path);
    assert(declarationText.endsWith('\n'));
    const declaration = JSON.parse(declarationText);
    const canonicalDeclaration = canonical(declaration);
    assert.equal(declarationText, `${canonicalDeclaration}\n`);
    assert.deepEqual(declaration, readJson(path));
    assert(!identities.has(declaration.identity), 'duplicate declaration identity');
    identities.add(declaration.identity);
    if (source.entry) {
      assert.equal(declaration.identity, source.entry.identity);
      assert.equal(Object.keys(declaration.interactions).length, source.entry.member_count);
    }
    const pathToModule = join(scratch, `${sequence}.mjs`);
    writeFileSync(pathToModule, cliOut('javascript-sdk', path));
    const module = await import(pathToFileURL(pathToModule).href);
    assert.deepEqual(module.declaration, declaration);
    const corpus = cliOut('conformance', path);
    if (source.corpus) assert.equal(corpus, readFileSync(join(dialect, source.corpus), 'utf8'));
    assert(corpus.endsWith('\n'));
    const rows = corpus.slice(0, -1).split('\n').map(line => JSON.parse(line));
    const grammar = declaration.format.split('/')[1];
    const format = `oaif.conformance-corpus/${grammar}`;
    const sha = digest(canonicalDeclaration);
    const hashes = checkCases(module, rows, sha, format);
    if (sequence === 0) {
      assert.throws(() => checkCases(module, rows.slice(1), sha, format), /missing interaction roles/);
      assert.throws(() => checkCases(module, [rows[0], ...rows], sha, format), /duplicate case/);
      assert.throws(() => checkCases(module, [{ ...rows[0], declaration_sha256: '0'.repeat(64) }, ...rows.slice(1)], sha, format));
    }
    managedCases += rows.length;
    acceptedHashes.push(...hashes);
    console.log(`${source.path}: ${rows.length} cases, ${hashes.length} admitted, declaration ${sha}`);
  }
  // Fixed release census from the exact published source, not a generic qualification threshold.
  assert.equal(identities.size, 27);
  assert.equal(managedCases, 918);
  assert.equal(acceptedHashes.length, 459);
  console.log(JSON.stringify({ declarations: identities.size, accepted_cases: acceptedHashes.length,
    rejected_cases: managedCases - acceptedHashes.length, accepted_value_digest: digest(acceptedHashes.join('\n') + '\n'),
    evidence_scope: 'released_generated_offline_reference_peer', qualification: 'NOT_RUN' }));
} finally {
  rmSync(scratch, { recursive: true, force: true });
}
