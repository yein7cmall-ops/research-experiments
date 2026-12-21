const test = require('node:test');
const assert = require('node:assert/strict');
const { grade } = require('./exam.js');

const tables = {
  a: '00001111', b: '00110011', c: '01010101',
  '!a': '11110000', '!b': '11001100', '!c': '10101010',
  'a^b': '00111100', 'a^c': '01011010', 'b^c': '01100110'
};

for (const [law, table] of Object.entries(tables)) {
  test(`${law}: perfect and inverted`, () => {
    const label = ({ a, b, c }) => Number(table[4 * a + 2 * b + c]);
    assert.deepEqual(grade(law, label), { n: 8, brier: 0, excess: 0, hits: 8, ambiguous: 0 });
    assert.deepEqual(grade(law, x => 1 - label(x)), { n: 8, brier: 1, excess: 1, hits: 0, ambiguous: 0 });
  });
}

test('only the eight binary triples, once each', () => {
  const seen = [];
  grade('a', function (x) {
    assert.equal(arguments.length, 1);
    assert.deepEqual(Reflect.ownKeys(x).sort(), ['a', 'b', 'c']);
    for (const v of Object.values(x)) assert.ok(v === 0 || v === 1);
    seen.push(`${x.a}${x.b}${x.c}`);
    return 0;
  });
  assert.deepEqual(seen.sort(), ['000', '001', '010', '011', '100', '101', '110', '111']);
});

test('ties and strict classification near 0.5', () => {
  assert.deepEqual(grade('a', () => 0.5), { n: 8, brier: 0.25, excess: 0.25, hits: 4, ambiguous: 8 });
  const result = grade('a', ({ a, b, c }) => b && c ? 0.5 : 0.5 + (a ? 1 : -1) * Number.EPSILON);
  assert.equal(result.hits, 7);
  assert.equal(result.ambiguous, 2);
  assert.deepEqual(grade('a', ({ a }) => a ? 0.75 : 0.25), { n: 8, brier: 0.0625, excess: 0.0625, hits: 8, ambiguous: 0 });
});

test('noise: expected loss and irreducible risk', () => {
  assert.deepEqual(grade('noise', () => 0.5), { n: 8, brier: 0.25, excess: 0, hits: 4, ambiguous: 8 });
  assert.deepEqual(grade('noise', ({ b }) => b), { n: 8, brier: 0.5, excess: 0.25, hits: 4, ambiguous: 0 });
  assert.deepEqual(grade('noise', () => 0.25), { n: 8, brier: 0.3125, excess: 0.0625, hits: 4, ambiguous: 0 });
});

test('reject invalid probabilities, predictors and laws', () => {
  for (const p of [-Number.MIN_VALUE, 1 + Number.EPSILON, NaN, Infinity, -Infinity, '0', false, null, undefined]) {
    assert.throws(() => grade('noise', () => p), RangeError);
  }
  assert.throws(() => grade('a', null), TypeError);
  for (const law of ['A', 'b^a', 'a^b^c', 'constructor', '__proto__', ['a'], null]) {
    assert.throws(() => grade(law, () => assert.fail('unexpected prediction')), RangeError);
  }
});

test('offline script without CommonJS', () => {
  const vm = require('node:vm');
  const source = require('node:fs').readFileSync(require.resolve('./exam.js'), 'utf8');
  const context = vm.createContext({});
  vm.runInContext(source, context);
  assert.equal(vm.runInContext("Exam.grade('c', x => x.c).hits", context), 8);
});
