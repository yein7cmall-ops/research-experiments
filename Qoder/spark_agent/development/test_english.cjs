'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const English = require('./english.js');

// Independent answer checks for this closed vocabulary, not general rules.
const words = text => new Set(text.trim().split(/\s+/));
const consonantSounds = words(`university useful uniform unicorn user unit euro ewe
  union unique unicycle universe utensil usual eulogy euphemism`);
const vowelSounds = words('honest hour honor heir honorary hourglass heiress heirloom');
const variable = words('herb historic historical homage hotel horrific humble');

const past = words(`baked danced smiled moved hoped liked loved closed saved waved
  arrived changed invited phoned breathed lived skated tasted shared chased
  walked jumped looked helped cooked washed finished painted visited listened
  worked started rained opened talked asked played enjoyed waited needed
  hiked joked raced typed named placed raised agreed decided cared
  believed admired created explored imagined noticed prepared promised refused rescued
  cleaned climbed counted crossed dusted ended filled fixed followed greeted
  joined kicked laughed locked missed packed pulled pushed shouted thanked`);
const plurals = words(`cars tables shoes students plates spoons kites roads baskets trees
  cups bags coins bells parks socks doors toys monkeys boys
  boxes foxes taxes classes dresses glasses bosses addresses benches lunches
  churches matches peaches brushes dishes wishes bushes crashes sandwiches beaches
  balls bottles beds birds boats coats pockets ducks floors girls
  lakes letters maps pens rings drums songs stars trays valleys
  mixes prefixes faxes lenses messes passes princesses waitresses coaches couches
  watches branches torches patches switches splashes leashes marshes rashes flashes`);

function auditArticles(rows) {
  const exceptions = [0, 0];
  for (const { word, y } of rows) {
    assert(!variable.has(word), `Variable pronunciation: ${word}`);
    const writtenVowel = /^[aeiou]/.test(word);
    const vowel = writtenVowel ? !consonantSounds.has(word) : vowelSounds.has(word);
    assert.equal(y, Number(vowel), word);
    if (writtenVowel !== vowel) exceptions[y]++;
  }
  assert(exceptions.every(n => n >= 2), 'Need exceptions in both directions');
  return `; spelling exceptions: ${exceptions.join('/')}`;
}

function auditForms(rows, options, answers) {
  for (const { word, y } of rows) {
    const forms = options.map(suffix => word + suffix.slice(1));
    assert(answers.has(forms[y]), `Unexpected form: ${forms[y]}`);
    assert(!answers.has(forms[1 - y]), `Ambiguous form: ${word}`);
  }
  return '';
}

function audit(english) {
  const options = [['a', 'an'], ['-d', '-ed'], ['-s', '-es']];
  const seen = new Set();
  assert(Array.isArray(english.tasks));
  assert.equal(english.tasks.length, 3);
  assert.equal(new Set(english.tasks.map(t => t.name)).size, 3);
  english.tasks.forEach((task, i) => {
    assert(typeof task.name === 'string' && task.name.trim());
    assert.deepEqual(Array.from(task.options), options[i]);
    assert(!('test' in { ...task }));
    assert(!('test' in JSON.parse(JSON.stringify(task))));
    for (const split of ['train', 'test']) {
      const rows = task[split];
      assert(Array.isArray(rows) && rows.length >= (i === 0 ? 64 : 32));
      const counts = [0, 0];
      for (const row of rows) {
        assert.deepEqual(Object.keys(row).sort(), ['word', 'y']);
        assert.match(row.word, /^[a-z]+$/);
        assert(row.y === 0 || row.y === 1);
        assert(!seen.has(row.word), `Repeated word: ${row.word}`);
        seen.add(row.word);
        counts[row.y]++;
      }
      assert.equal(counts[0], counts[1]);
      const detail = i === 0 ? auditArticles(rows)
        : auditForms(rows, task.options, i === 1 ? past : plurals);
      console.log(`${task.name} ${split}: ${counts.join('/')}${detail}`);
    }
  });
  return seen.size;
}

const total = audit(English);
const source = fs.readFileSync(require.resolve('./english.js'), 'utf8');
const context = vm.createContext({});
vm.runInContext(source, context);
const browser = vm.runInContext('English', context);
// Include non-enumerable holdouts explicitly in the auditor's comparison.
const snapshot = api => JSON.stringify(api.tasks.map(t => ({ ...t, test: t.test })));
assert.equal(snapshot(browser), snapshot(English));
console.log(`PASS: ${total} unique words; CommonJS and classic script agree.`);
