'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { isProxy } = require('node:util').types;

// Stable key order, without invoking getters or silently losing non-JSON values.
function json(value, stack = new Set()) {
  if (value === null || typeof value === 'boolean' || typeof value === 'string')
    return JSON.stringify(value);
  if (Number.isFinite(value)) return Object.is(value, -0) ? '-0' : String(value);
  if (typeof value !== 'object' || isProxy(value) || stack.has(value))
    throw new TypeError('Expected acyclic JSON data');

  const array = Array.isArray(value);
  const proto = Object.getPrototypeOf(value);
  if (array ? proto !== Array.prototype : proto !== Object.prototype && proto !== null)
    throw new TypeError('Expected plain JSON data');
  const keys = Object.keys(value);
  if (Reflect.ownKeys(value).length !== keys.length + Number(array) ||
      (array && (keys.length !== value.length || keys.some((k, i) => k !== String(i)))))
    throw new TypeError('Invalid JSON properties or sparse array');

  stack.add(value);
  if (!array) keys.sort();
  const parts = keys.map(key => {
    const desc = Object.getOwnPropertyDescriptor(value, key);
    if (!Object.hasOwn(desc, 'value')) throw new TypeError('JSON accessor');
    const text = json(desc.value, stack);
    return array ? text : JSON.stringify(key) + ':' + text;
  });
  stack.delete(value);
  return array ? '[' + parts.join(',') + ']' : '{' + parts.join(',') + '}';
}

function seal(fields) {
  const digest = createHash('sha256').update(json(fields)).digest('hex');
  return { digest, bytes: Buffer.from(json({ ...fields, digest }) + '\n') };
}

function readFile(file) {
  const before = fs.lstatSync(file);
  if (!before.isFile()) throw new Error('Expected a regular vault file');
  const fd = fs.openSync(file, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0));
  try {
    const stat = fs.fstatSync(fd);
    if (!stat.isFile() || stat.dev !== before.dev || stat.ino !== before.ino)
      throw new Error('Vault file changed during open');
    return fs.readFileSync(fd);
  } finally {
    fs.closeSync(fd);
  }
}

// A hard link publishes the complete file atomically, never replacing a winner.
function publish(file, bytes) {
  const tmp = path.join(path.dirname(file), `.${randomUUID()}.tmp`);
  const fd = fs.openSync(tmp, 'wx', 0o600);
  try {
    try {
      fs.writeFileSync(fd, bytes);
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
    try {
      fs.linkSync(tmp, file);
    } catch (err) {
      if (err.code !== 'EEXIST') throw err;
      if (!readFile(file).equals(bytes)) throw new Error('Vault conflict: ' + path.basename(file));
    }
  } finally {
    fs.unlinkSync(tmp);
  }
}

function stepName(step) {
  if (!Number.isSafeInteger(step)) throw new TypeError('Expected a safe integer step');
  return `${step}.json`;
}

function open(dir, identity) {
  if (typeof dir !== 'string' || !path.isAbsolute(dir) ||
      (process.platform === 'win32' && !/^[a-z]:[\\/]/i.test(dir)))
    throw new TypeError('Expected an absolute local directory');
  if (!identity || typeof identity !== 'object' || Array.isArray(identity))
    throw new TypeError('Expected a JSON identity object');
  const id = seal({ identity });
  const root = path.resolve(dir);
  const manifest = path.join(root, 'identity.json');
  try {
    fs.mkdirSync(root, { mode: 0o700 });
  } catch (err) {
    if (err.code !== 'EEXIST') throw err;
  }

  function checkDir() {
    if (!fs.lstatSync(root).isDirectory()) throw new Error('Invalid vault directory');
  }
  function checkIdentity() {
    checkDir();
    if (!readFile(manifest).equals(id.bytes)) throw new Error('Vault identity mismatch or corruption');
  }

  checkDir();
  if (!fs.lstatSync(manifest, { throwIfNoEntry: false })) {
    // Never assign a new identity to orphaned snapshots.
    if (fs.readdirSync(root).some(name => /^-?\d+\.json$/.test(name))) checkIdentity();
    else publish(manifest, id.bytes);
  }
  checkIdentity();

  function snapshot(step, state) {
    return seal({ identity: id.digest, step: step || 0, state });
  }
  function save(step, state) {
    const file = path.join(root, stepName(step));
    const record = snapshot(step, state);
    checkIdentity();
    publish(file, record.bytes);
    return record.digest;
  }
  function read(step) {
    const file = path.join(root, stepName(step));
    checkIdentity();
    const bytes = readFile(file);
    const record = JSON.parse(bytes.toString('utf8'));
    if (record?.step !== step || !snapshot(step, record.state).bytes.equals(bytes))
      throw new Error('Snapshot step or digest mismatch');
    return record.state;
  }
  function steps() {
    checkIdentity();
    const result = [];
    for (const entry of fs.readdirSync(root, { withFileTypes: true })) {
      const step = Number(entry.name.slice(0, -5));
      if (Number.isSafeInteger(step) && entry.name === stepName(step)) {
        if (!entry.isFile()) throw new Error('Invalid snapshot file');
        result.push(step);
      }
    }
    return result.sort((a, b) => a - b);
  }
  function latest() {
    const last = steps().at(-1);
    return last === undefined ? null : read(last);
  }
  return { save, read, steps, latest };
}

module.exports = { open };
