const test=require('node:test'),assert=require('node:assert/strict'),C=require('./contrast.js');
for(const pair of ['ab','bc','ac'])for(const sign of ['','!'])test(`对照 ${pair} ${sign||'正向'}：仅重复 vs 选择分歧条件`,()=>{
  const a=C.example(pair,sign+pair[0],'ask'),b=C.example(pair,sign+pair[1],'ask');
  assert.deepEqual(a.before,b.before);assert.deepEqual(a.old,b.old);
  assert.equal(a.query,b.query);assert.notEqual(a.answer,b.answer);
  for(const [side,k] of [[a,pair[0]],[b,pair[1]]]){
    assert.equal(side.before.answers.filter(v=>v===null).length,4);
    assert.equal(side.before.answers[side.query],null);
    assert.deepEqual(side.after.rules,[sign+k]);
    const changed=C.example(pair,sign+k,'replay');assert.equal(changed.after.rules.length,2);
    const untouched=C.example(pair,sign+k,'wait');assert.deepEqual(untouched.after,side.before);
    for(let i=0;i<8;i++)assert.equal(side.after.answers[i],Number(i.toString(2).padStart(3,'0')['abc'.indexOf(k)]) ^ Number(!!sign));
  }
});
test('同一观测自相矛盾，空解释集只能返回未知',()=>{
 const x={a:0,b:1,c:0};let ans=C.infer([[x,1],[x,0]]);assert.deepEqual(ans.rules,[]);assert.deepEqual(ans.answers,Array(8).fill(null));assert.equal(ans.request,-1);
});
test('固定原版过度自信的反例',()=>{
 const c=C.example('ab','a','wait');assert.equal(c.old[2],.98);assert.equal(c.before.answers[2],null);
});
