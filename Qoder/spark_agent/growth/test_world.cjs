'use strict';
const assert = require('node:assert/strict');
const {sense, outcome} = require('./world.js');
const laws = ['a','b','c','!a','!b','!c','a^b','a^c','b^c','noise'];
const max = 2147483647;
for (const [i, low, high] of [[0,1,max],[1,0,4095],[2,0,2]]) {
  for (const bad of [low-1,high+1,1.5,NaN,Infinity,'1',1n,true,null,undefined,{},[1]]) {
    const args = [1,0,0];
    args[i] = bad;
    assert.throws(() => sense(...args));
    for (const law of ['a','noise']) assert.throws(() => outcome(...args,law));
  }
}
for (const bad of ['','A','a ','c^b','toString',null,undefined,1,['a'],new String('a')]) {
  assert.throws(() => outcome(1,0,0,bad), TypeError);
}
assert.throws(() => sense(1,0));
assert.throws(() => sense(1,0,0,'a'));
assert.throws(() => outcome(1,0,0));
assert.throws(() => outcome(1,0,0,'a',0));

function snapshot(i) {
  const args = [42, i >> 2, (i % 4) % 3];
  return [sense(...args), ...laws.map(law => outcome(...args,law))];
}
const saved = Array.from({length:1024}, (_,i) => snapshot(i));
for (let j=0; j<1024; j++) {
  const i = (j * 733 + 11) % 1024;
  for (let k=0; k<j%7; k++) outcome(42,j,k%3,'noise');
  assert.deepEqual(snapshot(i), saved[i]);
}

const seeds = [1,2,42,123456,max-1,max];
let total = 0, ones = 0;
for (let ch=0; ch<3; ch++) {
  const counts = Array(8).fill(0), noise = Array(8).fill(0);
  for (const seed of seeds) {
    for (let t=0; t<4096; t++) {
      const s = sense(seed,t,ch);
      const {a,b,c} = s;
      assert.deepEqual(s,{a,b,c});
      const n = outcome(seed,t,ch,'noise');
      for (const bit of [a,b,c,n]) assert.ok(bit === 0 || bit === 1);
      const expected = [a,b,c,+!a,+!b,+!c,+(a!==b),+(a!==c),+(b!==c)];
      expected.forEach((bit,i) => assert.equal(outcome(seed,t,ch,laws[i]),bit));
      const bin = 4*a + 2*b + c;
      counts[bin]++;
      noise[bin] += n;
      ones += n;
      total++;
    }
  }
  counts.forEach((count,i) => {
    assert.ok(Math.abs(count/(4096*seeds.length) - 1/8) < 0.012);
    assert.ok(Math.abs(noise[i]/count - 0.5) < 0.05);
  });
}
assert.ok(Math.abs(ones/total - 0.5) < 0.01);
console.log(`PASS: ${total} samples, 8/8 combinations per channel, noise ${(100*ones/total).toFixed(2)}%`);
