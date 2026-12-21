'use strict';
const A=require('./archive.cjs'),V=require('./value_of_information'),Q=require('./check_inquiry'),W=require('./inquiry_world'),assert=require('node:assert/strict');
const spec={seeds:[36001,36128],histories:['predictive','irrelevant'],arms:['learned','always','never','untrained','swapped'],
 rationale:'The earlier 240/256 waste cannot be solved by magically knowing a hidden variable: under the two families observations are statistically indistinguishable before measurement. Add explicit, imperfect side information. A neutral binary context has P(useful | cue)=.875/.125 or .5/.5, assignment flipped across seeds. No cue has fixed reward. Each 32-unit training episode chooses by learned prediction improvement minus cost. Re-evaluate frozen decisions on new worlds, balanced exactly within cue. Same public view and no hidden seed/type input. No label of whether a sensor is useful is ever given to the controller.',
 training:'64 episodes plus 32 disjoint test episodes per seed. All episodes begin with four identical A=B probes, then choose whether to buy D. During the rest use the same neural query learner in all arms, sensor decision irrevocable until next episode. No test-time training of the policy, no score feedback. Report balance: excess full-input Brier plus 0.02 per unit for the 3-unit purchase. Also report unpenalized loss; buying D always has the most information.',
 gate:'Predictive context only: net cost beats both always and never and swapped by >0.005, wins more than half seeds against each, sensor bought in >70% of useful and <30% of noise worlds. Noninformative control must have <.05 absolute open-rate difference; report any failure. Cost valuation fixed before measurement; no claims of unaided identification.'};
const copy=structuredClone;
function rng(seed){let x=seed;return n=>{x^=x<<13;x^=x>>>17;x^=x<<5;return Math.floor((x>>>0)*n/4294967296);};}
function shuffle(xs,r){const ys=xs.slice();for(let i=ys.length-1;i>0;i--){const j=r(i+1);[ys[i],ys[j]]=[ys[j],ys[i]];}return ys;}
function decks(seed,hist){
 const rng0=rng(seed*931),fav=seed%2;
 const deck=(count,offset)=>shuffle(Array.from({length:count},(_,i)=>{const cue=i%2,threshold=hist==='irrelevant'?4:cue===fav?7:1;return {cue,useful:Math.floor(i/2)%8<threshold};}),rng0).map((v,i)=>({...v,seed:seed*1000+offset+i}));
 return {train:deck(64,0),test:deck(32,100)};
}
function episode(s,env,arm,train){
 const w=W.create(env.seed,env.useful?'hidden':'noise'),q=Q.create();
 function sample(x){const p=Q.report(q,x).p,y=W.ask(w,x);Q.learn(q,x,y);return (p-y)**2;}
 for(const x of [0,3,4,7])sample(x);
 const cue=arm==='swapped'?1-env.cue:env.cue;
 const picked=V.choose(s,cue);const paid=arm==='always'?1:arm==='never'?0:picked.pay;
 if(paid){assert(W.unlock(w));Q.open(q);}
 const errors=[];while(w.remaining){const act=Q.choose(q,W.publicView(w),true);errors.push(sample(act.x));}
 if(train){V.settle(s,cue,paid,errors);return;}
 const excess=A.mean(Array.from({length:16},(_,x)=>(Q.report(q,x%(1<<q.net.width)).p-W.grade(w,x))**2));
 return {excess,paid,net:excess+.06*paid,useful:env.useful};
}
function one(seed,hist){const s=V.create(),d=decks(seed,hist);for(const e of d.train)episode(s,e,'learned',true);
 const before=copy(s),out={seed,hist,trained:s};
 for(const arm of spec.arms){
  const a=arm==='untrained'?V.create():s;
  const rec=d.test.map(e=>episode(a,e,arm,false));assert.deepEqual(s,before);
  const rate=useful=>A.mean(rec.filter(r=>r.useful===useful).map(r=>r.paid));
  out[arm]={net:A.mean(rec.map(r=>r.net)),excess:A.mean(rec.map(r=>r.excess)),openHidden:rate(true),openNoise:rate(false)};
 }return out;
}
if(!A.plan('value_test',['value_test.cjs','value_of_information.js','scientist.js','check_inquiry.js','inquiry_world.js','../neuro/circuit.js'],spec))process.exit(0);
const rows=[],summary={};
for(const hist of spec.histories){
 const group=Array.from({length:128},(_,i)=>one(36001+i,hist));rows.push(...group);
 summary[hist]=Object.fromEntries(spec.arms.map(arm=>[arm,{...Object.fromEntries(Object.keys(group[0][arm]).map(k=>[k,A.mean(group.map(g=>g[arm][k]))])),gain:A.paired(group.map(r=>r[arm].net-r.learned.net))}]));
}
const u=summary.predictive.learned,v=summary.irrelevant.learned;
const gates={utility:['always','never','swapped'].every(a=>{const r=summary.predictive[a].gain;return r.mean>.005&&r.up>64;}),discrimination:u.openHidden>.70&&u.openNoise<.30,negative:Math.abs(v.openHidden-v.openNoise)<.05};
A.save('value_test',{summary,gates,rows});console.log(JSON.stringify(summary),gates);
