'use strict';
// Prospective replication of the *mechanism*, not a new test of prediction quality.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const assert=require('node:assert/strict');
const file=name=>path.join(__dirname,name);
const digest=name=>crypto.createHash('sha256').update(fs.readFileSync(file(name))).digest('hex');
const L=require('./lab.js');
const save=(name,data)=>{
  const text=JSON.stringify(data,null,2)+'\n';
  if(fs.existsSync(file(name)))assert.equal(fs.readFileSync(file(name),'utf8'),text,name+' drift');
  else fs.writeFileSync(file(name),text,{flag:'wx'});
};
assert.equal(digest('protocol.json'),'8fb8cf8aad3d6e3d2682802fcf2c10096ddecfa8461cbbaa39f741d371b17881');
for(const [name,value] of Object.entries(require('./protocol.json').pins))assert.equal(digest(name),value);
const design={implementation:digest('revisit.cjs'),original:digest('protocol.json'),seeds:[9101,9148],
  options:{alt:'b',post:'a^b',code:7},side:1,steps:[73,366],
  protocol:'Each 384-step run supplies all intervention points 73..366 inclusive. No selection based on outcomes. Swap only the selected site synapses after forcing either binary feedback, in BOTH recipient backgrounds. No further learning. Require all four paths identical through first natural revisit (within 12 steps), same tick, site, input and target. Allow exactly six further actions with return disabled. Both pairs must predict a higher p from weights trained on 1 than on 0 AND differ in at least one of those actions within each pair. Negative control: cut the error-to-action return at that revisit too. Within each pair no subsequent choice may differ; revisit predictions must remain unchanged by this cut.',
  reporting:'Count seeds with >=1 such event and all denominators. Also count both-pair first-action changes and usual unmanipulated twins with at least one choice difference in steps 193..288. Overlapping windows are dependent, not statistical replicates. Diagnostic only, same synthetic family. No change to previous score or promotion criteria.'};
function replicate(seed){
  const o={seed,...design.options},b=L.run(o,design.side),a=L.run(o,0);
  assert.deepEqual(a.states.slice(0,73),b.states.slice(0,73));
  const natural=a.rows.slice(192,288).filter(r=>b.rows[r.at].j!==r.j).length;
  const record={seed,natural,tested:0,matched:0,changed:0,immediate:0,cutChanges:0,examples:[]};
  for(let t=design.steps[0];t<=design.steps[1];t++){
    record.tested++;
    const v=L.crossover(b,t-1),m=v.matrix;
    if(!v.match||!m.every(x=>x.visits.join(',')===m[0].visits.join(',')))continue;
    record.matched++;
    const c=L.crossover(b,t-1,true);
    assert.equal(c.match,true);
    for(let i=0;i<4;i++){
      const {later,...before}=m[i],{later:cutLater,...cutBefore}=c.matrix[i];
      assert.deepEqual(before,cutBefore);
      assert.equal(before.at+1,t+before.visits.length);
      assert.equal(later.length,6);assert.equal(cutLater.length,6);
    }
    if(c.diffs.some(n=>n!==-1))record.cutChanges++;
    if(v.useful){record.changed++; record.examples.push(t);if(v.diffs.every(n=>n===0))record.immediate++;}
  }
  return record;
}
function main(){
  if(process.argv[2]==='lock'){
    assert(!fs.existsSync(file('revisit_results.json')));save('revisit_plan.json',design);
    console.log('plan',digest('revisit_plan.json'));return;
  }
  assert.deepEqual(require('./revisit_plan.json'),design);
  const records=[];
  for(let seed=design.seeds[0];seed<=design.seeds[1];seed++)records.push(replicate(seed));
  const totals=Object.fromEntries(['tested','matched','changed','immediate','cutChanges'].map(k=>[k,records.reduce((n,x)=>n+x[k],0)]));
  totals.seeds=records.length;totals.withChange=records.filter(x=>x.changed>0).length;
  totals.withNaturalDifference=records.filter(x=>x.natural>0).length;
  save('revisit_results.json',{plan:digest('revisit_plan.json'),totals,records});
  console.log(totals, digest('revisit_results.json'));
  assert.equal(totals.cutChanges,0,'return cut did not isolate the action path');
}
main();
