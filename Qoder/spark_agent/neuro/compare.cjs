// Stage the design before running the eight independent combinations. Never combine their decisions.
'use strict';
const fs=require('node:fs'),path=require('node:path'),hash=require('node:crypto'),assert=require('node:assert/strict');
const C=require('./circuit'),L=require('./lab'),W=require('../growth/world'),E=require('../growth/exam'),legacy=require('../growth/branch');
const file=n=>path.join(__dirname,n), digest=name=>hash.createHash('sha256').update(fs.readFileSync(file(name))).digest('hex');
function put(name,o){
  const data=JSON.stringify(o,null,2)+'\n';
  if(fs.existsSync(file(name)))assert(digest(name)===hash.createHash('sha256').update(data).digest('hex'),name+' does not match');
  else fs.writeFileSync(file(name),data,{flag:'wx'});
}
const pins=Object.fromEntries(['circuit.js','lab.js','compare.cjs','../growth/world.js','../growth/exam.js','../growth/brain.js','../growth/branch.js'].map(k=>[k,digest(k)]));
const spec={pins,version:1,seeds:[8101,8148],conditions:L.conditions,combos:'1=homeostatic feedback, 2=delayed nonlinear coincidence branches, 4=reduced HH rather than LIF. Integer bit mask. Each executes alone.',
  design:'Reuses the old synthetic family, no private data, no real device. No estimation of biological cognition or hardware efficiency. Each of 48 fresh seeds has 4 paired conditions and 2 alternate histories. One actuator choice per step, 384 steps. No activity from unchosen sites. Same simulator and tick budget, not compute matched.',
  endpoint:'Mean of pre-update Brier loss on 8 read-only address probes at site 1, ticks 193..288 (1-based). Average both histories then four conditions per seed. Smaller is better. Secondary: same calculation on a shared round-robin observation stream; end risk at stable and noise sites. Equal inputs in the shared stream by clamping motor outputs, not a free-running benchmark.',
  confirmation:'Software developmental check only. Test FULL against pure LIF, three single omissions, and legacy active. Paired percentile bootstrap 10000 draws by seed, simultaneous Bonferroni 95% (0.005,0.995 per comparison). To call full better require all five lower bounds >0.01 with stable and excess noise loss <= pure LIF +0.01. No changing arms or thresholds after seeing results.',
  diagnostic:'Default demo seed 42 was used in development. Prior 1-action check gave no strict switches; the widened 6-action check is post hoc. Examine both feedback signs and both sets of weights at all ticks 73..382 on the intervened twin. Follow up to 12 steps with writes frozen for the first revisit to original site. Only compare same time, site, stimulus and target. From that revisit suppress all subsequent error updates. Require prediction increase and a change in up to 6 subsequent actions in both recipient states, absent with the return path cut. Report both denominators. This demonstrates dependence, not prevalence or utility.'};
const mean=a=>a.reduce((v,x)=>v+x,0)/a.length;
const names=['free','matched','stable','noise'];
function metrics(o,side){
  // The probes use neither simulation actions nor state updates. The matched run severs only the action selector.
  const s=C.init(L.flagBits(o.code)),m=C.init(L.flagBits(o.code));let free=0,matched=0;
  for(let t=0;t<384;t++){
    if(t>=192&&t<288){free+=L.grade(s,0,o.post);matched+=L.grade(m,0,o.post);}
    const r=L.step(s,o,side),a=L.step(m,o,side,{blockMotor:7^(1<<(t%3))});
    assert(!r.idle&&a.j===t%3);
  }
  return [free/96,matched/96,L.grade(s,1,'b^c'),L.grade(s,2,'noise')-.25];
}
function previous(o,side){
  const {Brain}=previous;const s=Brain.create();let score=0;
  const config=legacy.options({seed:o.seed,alternative:o.alt,future:o.post});
  for(let t=0;t<384;t++){
    if(t>=192&&t<288)score+=E.grade(o.post,x=>Brain.predict(s,0,x)).brier;
    const row=legacy.next(config,s,side);
    assert.equal(row.y,W.outcome(o.seed,t,row.j,L.law(o,side,t,row.j)));
  }
  return score/96;
}
previous.Brain=require('../growth/brain.js');
function paired(x){
  let z=8241;function pick(){z^=z<<13;z^=z>>>17;z^=z<<5;return x[Math.floor((z>>>0)*x.length/4294967296)];}
  const sampled=Array.from({length:10000},()=>mean(x.map(pick))).sort((a,b)=>a-b);
  return {gain:mean(x),lower:sampled[49],upper:sampled[9950],wins:x.filter(v=>v>0).length,losses:x.filter(v=>v<0).length};
}
function evidence(){
  const demo=L.run();const sample={tested:0,matched:0,bothImmediate:0,bothWithinSix:0,examples:[],first:null,leak:0};
  for(let i=72;i<382;i++){
    const v=L.crossover(demo,i);sample.tested++;
    if(!v.match)continue;
    sample.matched++;
    const control=L.crossover(demo,i,true);
    if(control.diffs.some(t=>t!==-1))sample.leak++;
    assert.deepEqual(control.matrix.map(z=>z.p),v.matrix.map(z=>z.p));
    if(v.useful){sample.bothWithinSix++;sample.examples.push(i+1);if(!sample.first)sample.first={step:i+1,details:v,control};if(v.diffs.every(t=>t===0))sample.bothImmediate++;}
  }
  assert.equal(sample.leak,0);return sample;
}
function report(){
  assert.deepEqual(JSON.parse(fs.readFileSync(file('protocol.json'))),spec);
  const seeds=[];
  for(let seed=spec.seeds[0];seed<=spec.seeds[1];seed++){
    const conditions=spec.conditions.map(([alt,post])=>{
      const o={seed,alt,post};const old=mean([0,1].map(side=>previous(o,side)));
      const ablations=Array.from({length:8},(_,code)=>{
        const arms=[0,1].map(side=>metrics({...o,code},side));
        return names.map((_,n)=>mean(arms.map(v=>v[n])));
      });
      return {old,ablations};
    });
    const byCode=Array.from({length:8},(_,i)=>Object.fromEntries(names.map((name,k)=>[name,mean(conditions.map(c=>c.ablations[i][k]))])));
    seeds.push({seed,old:mean(conditions.map(c=>c.old)),byCode,conditions});
  }
  const average=seeds[0].byCode.map((_,i)=>Object.fromEntries(names.map(k=>[k,mean(seeds.map(s=>s.byCode[i][k]))])));
  const old=mean(seeds.map(s=>s.old));const comparisons={};
  for(const i of [0,6,5,3,'old'])comparisons[i]=paired(seeds.map(s=>(i==='old'?s.old:s.byCode[i].free)-s.byCode[7].free));
  const beatsAll=Object.values(comparisons).every(x=>x.lower>.01);
  const safe=['stable','noise'].every(key=>average[7][key]-average[0][key]<=.01);
  const out={protocol:digest('protocol.json'),average,old,comparisons,beatsAll,safe,passed:safe&&beatsAll,diagnostic:evidence()};
  put('summary.json',out);put('by_seed.json',{columns:names,seeds});
  console.table(average);console.table(comparisons);console.log({old,passed:out.passed,guard:safe});console.log('crossover',JSON.stringify(out.diagnostic));
  console.log('summary',digest('summary.json'),'detail',digest('by_seed.json'));
}
if(process.argv[2]==='lock'){
  assert(!fs.existsSync(file('summary.json')));put('protocol.json',spec);console.log('locked',digest('protocol.json'));
}else report();
