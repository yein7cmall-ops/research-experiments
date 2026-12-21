'use strict';
const assert=require('node:assert/strict'),L=require('./cohort.cjs'),B=require('./agency'),H=require('./habitat'),A=require('./archive.cjs');
const ids=['answer','neutral','signal','explain','inverse','without_trace','identical','external','newborn'];
for(const id of ids){const z=L.verify(id);assert.equal(z.until,id==='answer'?0:65536);console.log(z.id,z.boundaries,z.verified);}
const one=id=>L.open(id).db.latest();assert.deepEqual(one('identical'),one('signal'));
const saved=one('answer');assert.equal(saved.t,0);assert.equal(saved.locked.p,.5);assert.equal(saved.locked.choice,saved.world.first.y);
const post=ids.slice(1,5).map(id=>L.open(id).db.read(0));
for(const q of post){assert.deepEqual(q.world,saved.world);assert.deepEqual(q.brain.language,post[0].brain.language);assert.deepEqual(q.events[0].locked,saved.locked);}
assert.deepEqual(L.open('newborn').db.read(0).brain,B.create());
const before=L.at(L.open('signal'),192),cut=L.open('without_trace');
assert.equal(cut.opts.cutSocial,true);assert.equal(L.open('signal').opts.cutSocial,undefined);
before.events.push({at:192,op:'removeReading'});assert.deepEqual(before,cut.db.read(192));
const q=one('newborn'),r=structuredClone(q);for(let i=0;i<100;i++)H.step(r);assert.equal(q.t,65536);assert.equal(r.t,65636);
assert.throws(()=>L.at(L.open('neutral'),65537));assert.throws(()=>L.open('../subject'));assert.throws(()=>L.branch('neutral',10,'neutral','same'));
const q1=one('external'),j=q1.world.first.glyph;assert(q1.brain.advice[j].adopt>0&&q1.brain.advice[j].seen>q1.brain.advice[j].adopt);
assert.equal(L.open('external').identity.teacher,A.digest('teacher_output.json'));assert.equal(one('neutral').brain.advice[j].seen,0);
console.log('All branches replayed with original versions and checked against parent snapshots.');
