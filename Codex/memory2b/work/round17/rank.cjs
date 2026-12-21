'use strict';
/* Risk estimation for isolated conditional previews. No item IDs, gold labels, task names
   or authors' categories participate in feature extraction. */
function normal(v){return String(v).normalize('NFKC').toLowerCase().replaceAll('’',"'").replace(/\s+/g,' ').trim()}
function escRE(v){return v.replace(/[.*+?^$()|[\]\\]/g,'\\$&')}
function nameRE(v){return /[\u3400-\u9fff]/.test(v)?new RegExp(escRE(v),'iu'):new RegExp('(?<![a-z0-9])'+escRE(v)+'(?![a-z0-9])','iu')}
function removeName(s,n){return s.replace(nameRE(n),' ').replace(/(^| )'s\b/g,' ').trim()}
function softmax(v){
 if(!Array.isArray(v)||v.length!==3||!v.every(Number.isFinite)) throw Error('需要三个有限的模型分数，顺序为支持、反驳、证据不足。');
 const m=Math.max(...v),z=v.map(x=>Math.exp(x-m)),sum=z.reduce((s,v)=>s+v,0);const p=z.map(t=>t/sum),ordered=p.slice().sort((a,b)=>b-a);
 const tag='TFU'[p.indexOf(ordered[0])];return {p,tag,gap:ordered[0]-ordered[1]};
}
const negative=/(不|没有|从未|从没|并非|无法|无权|没能|尚未|还没|禁止|不准|拒绝|不能|不许|取消|不再|只收|休息|停止|歇业|关门|停业|休业|关闭|作废|\b(?:nowhere|never|doesn't|didn't|won't|can't|isn't|don't|no|not|only|neither|closed|unavailable|untrue|without|deny|denies|banned|forbid\w*|ban\w*|prohibit\w*|disallow\w*|refus\w*|cashless|fails?|failed|unable|off duty)\b)/iu;
const dependent=/(?:前者|后者|分别|代答|代为|替[他她]|曾用|原名|别名|简称|改口|撤回|更正|转达|转述|两家|两人|两位|那家|那位|其中|他们|我们|原来|原先|先前|只有|相反|另外一|另一个|受托|绰号|昵称|\b(?:former|latter|both|neither|each|one of|speaking for|nickname|known as|refers? to|earlier|corrected|withdraw\w*|retract\w*|instead|originally|initially|previously|used to|said|he|her|him|she|their|they|that one|same|other one|respectively|on behalf|other than)\b)/iu;
const unknown=/(?:不清楚|没说|没提|没消息|尚无|没有消息|不确定|不知道|没有说明|不明|未知|有待|没确认|还没公布|未公布|待定|暂无|没查到|查不到|尚未确认|\b(?:unsure|unknown|unclear|unconfirmed|no (?:news|info\w*|updates?|details?|word|decision)|not (?:known|clear|yet announced|certain)|didn't say|don't know|has not said|not sure)\b)/iu;
const TIME=/(?:今|明|昨|后|前)(?:天|晚|早|年|夜|日)|(?:上|本|下|这)(?:月|周|季度|学期)|(?:周|星期|礼拜)[一二三四五六日天]|工作日|周末|上午|下午|晚上|中午|早上|上班前|下班后|[0-9]{1,2}[:：][0-9]{2}|\b(?:today|tonight|yesterday|tomorrow|morning|evening|afternoon|weekend|weekday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|(?:this|last|next) (?:month|year|week|semester|term))s?\b/giu;
const STOP=new Set('a an and or that the have has had is are was were will would does do doing not no from to of with for in by its as can may at on it he she they their there this all a any be been get got now new does did some one only just yet also available provide provides available offer offers allows accept accepts is near which your my me'.split(' '));
function terms(s,unit='mono'){
 const word=(s.match(/[a-zà-ÿ0-9]+/giu)||[]).filter(x=>!STOP.has(x)&&x.length>1).map(x=>x.length>4?x.replace(/ies$/,'y').replace(/s$/,''):x);
 const zh=(s.replace(/已经|现在|可以|服务|提供|允许|支持|接受|能够|今天|关于|明确|表示|消息|现场|那里|具体|请问|是否|目前|刚刚/gu,' ').match(/[\u3400-\u9fff]+/gu)||[]);
 let a=[];
 if(unit==='mono')a=zh.flatMap(c=>[...c].filter(z=>!'是的我在和他她它这有了里上来给到就下过都能也会不没于很该要还已'.includes(z)));
 else a=zh.flatMap(c=>Array.from({length:c.length-1},(_,j)=>c.slice(j,j+2)));
 if(unit==='bi'&&word.length>1)return new Set([...a,...word.slice(1).map((x,i)=>word[i]+' '+x)]);
 return new Set([...a,...word]);
}
function overlap(reference,candidate){return [...reference].filter(x=>candidate.has(x)).length/Math.max(1,reference.size)}
function features(q){
 const name=normal(q.target),alt=normal(q.other),h=normal(q.claim),ss=q.sentences.map(normal),v=softmax(q.scores);
 const a=nameRE(name),b=nameRE(alt),matched=ss.filter(t=>a.test(t)),others=ss.filter(t=>b.test(t)),local=matched.map(t=>removeName(t,name)).join(' '),noise=others.map(t=>removeName(t,alt)).join(' '),claim=removeName(h,name),all=ss.join(' ');
 const unique=(matched.length===1&&ss.every(t=>a.test(t)!==b.test(t))&&!b.test(h)),refer=dependent.test(all);
 const qt=terms(claim),t=terms(local),s=terms(noise),bi=terms(claim,'bi'),c=overlap(qt,t),d=overlap(qt,s),e=overlap(bi,terms(local,'bi')),f=overlap(bi,terms(noise,'bi'));
 const time=new Set(claim.match(TIME)||[]),obs=new Set(local.match(TIME)||[]),mismatch=time.size&&obs.size&&!overlap(time,obs);
 const localNeg=negative.test(local),noiseNeg=negative.test(noise),unk=unknown.test(local);
 const act=q.action;
 const ft={eng:+(q.lang==='en'),write:+(act==='WRITE'),cancel:+(act==='CANCEL'),ask:+(act==='ASK'),pt:v.p[0],pf:v.p[1],pu:v.p[2],gap:v.gap,weak:+(v.gap<.3),length:Math.log1p(all.length),depth:ss.length,localCount:matched.length,shared:+ss.some(t=>a.test(t)&&b.test(t)),implicit:+ss.some(t=>!a.test(t)&&!b.test(t)),refer:+refer,one:+unique,simple:+(unique&&!refer),localNeg:+localNeg,noiseNeg:+noiseNeg,localUnknown:+unk,scopeMist:+(!!mismatch),localCov:c,foreignCov:d,spanCov:e,foreignSpan:f,diff:d-c,sharedOnly:+(c===0&&d>0),weakSlot:+(c<.5&&d>c),localExact:+(local.replace(/[.!。！?？]/g,'')===claim.replace(/[.!。！?？]/g,'')),same:+(c===1),small:+(qt.size<=1),noDirect:+(c===0),noSpan:+(e===0),coverageNoise:Math.max(0,d-c)*Number(unique),localAffirm:+(unique&&!localNeg&&c>.5),localDeny:+(unique&&localNeg&&c>.4),crossNeg:+(unique&&localNeg!==noiseNeg),switchNeg:+(unique&&noiseNeg&&!localNeg&&act==='CANCEL'),missingSlot:+(unique&&!localNeg&&c<.4&&d>=.5),clash:+(act==='WRITE'&&localNeg&&c>.3),vague:+(act!=='ASK'&&unk),unclear:+(act==='ASK'&&unique&&c>.75),ratio:Math.min(4,(local.length+1)/(claim.length+1))};
 for(const k of ['write','cancel','ask'])for(const j of ['localCov','spanCov','refer','localNeg','noiseNeg','gap','simple','scopeMist','coverageNoise'])ft[k+'_'+j]=ft[k]*ft[j];
 for(const x of Object.values(ft))if(!Number.isFinite(x))throw Error('Nonfinite input');return ft;
}
function sigmoid(x){return 1/(1+Math.exp(-Math.max(-40,Math.min(40,x))))}
function score(features,model){let y=model.intercept;for(let j=0;j<model.names.length;j++){const name=model.names[j];y+=model.coeffs[j]*(features[name]-model.mean[j])/model.scale[j]}return sigmoid(y)}
function area(q,models){
 const f=features(q);let risk=score(f,models.risk),probUnknown=score(f,models.unknown);
 return {risk,probUnknown,action:q.action!=='ASK'&&probUnknown>=models.cutoff?'ASK':q.action};
}
module.exports={area,score,sigmoid,features,softmax};
