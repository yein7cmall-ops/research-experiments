const fs=require('node:fs'),path=require('node:path');
const data={summary:require('./experiment/summary.json').summary,trace:require('./experiment/trace.json'),
  timing:require('./experiment/timing.json').summary,transfer:require('./transfer/summary.json'),
  horizon:require('./joint/horizon.json').summary,joint:require('./joint/summary.json').main,
  budget:require('./joint/budget.json').summary,
  events:require('./transfer/growth.json').rows[0].flip.scores.grow.events,
  noise:Object.fromEntries(Object.entries(require('./transfer/patience.json')).map(([k,x])=>[k,x.summary.flip]))};
const crypto=require('node:crypto'),assert=require('node:assert/strict');
const get=name=>fs.readFileSync(path.join(__dirname,name),'utf8');
function between(file,a,b){
  const src=get(file),i=src.indexOf(a),j=src.indexOf(b,i+1);
  assert(i>=0&&j>i);return src.slice(i,j);
}
// 直接内嵌此次实验使用的求解器、学习器、读数接口及世界生成器。浏览器只预存散列后的随机流起点。
const starts={};
for(let seed=3001;seed<=3128;seed++)starts[seed]=Object.fromEntries(['target','input','feedback'].map(k=>
  [k,crypto.createHash('sha256').update('joint-1/'+seed+'/'+k).digest().readUInt32BE(0)]));
const core=between('transfer/growth.cjs','function encode(','function trainSource(')+between('transfer/growth.cjs','function solve(','function maskFor(');
const gate=between('joint/threshold.cjs','function threshold(','module.exports');
const learner=between('joint/learner.cjs','const valid=','module.exports').replace("require('./threshold.cjs').threshold(mode)","threshold(mode)");
const generator=between('joint/run.cjs','function rng(','function one(');
const engine=`const replayEngine=(()=>{
 const assert=ok=>{if(!ok)throw Error('本地模拟未通过动作或计费检查')};
 const price=.07, starts=${JSON.stringify(starts)},seed32=(s,k)=>starts[s][k];
 ${core}
 ${gate}
 const create=(()=>{${learner}
 return create;})();
 ${generator}
 return {create,generate,execute,expr,configs};
})();`;
const template=get('page.html').replace('__DATA__',()=>JSON.stringify(data)).replace('__ENGINE__',()=>engine);
fs.mkdirSync(path.join(__dirname,'../outputs'),{recursive:true});
fs.writeFileSync(path.join(__dirname,'../outputs/第三次测量值得吗.html'),template);
