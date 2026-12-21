import fs from 'node:fs';import crypto from 'node:crypto';import {fileURLToPath} from 'node:url';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const rows=JSON.parse(fs.readFileSync('x2_input.json','utf8'));
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
function save(name,data){const a=JSON.stringify(data,null,2);if(fs.existsSync(name)){if(a!==fs.readFileSync(name,'utf8'))throw new Error('already locked '+name)}else fs.writeFileSync(name,a,{flag:'wx'});}
const plan={source:hash(fs.readFileSync('x2_input.json')),code:hash(fs.readFileSync('review.mjs')),n:rows.length,purpose:'Current chat assistant. One T/F/U verdict for each original source pair after a trusted index identifies the relevant record. It does not see 2B outputs or reference labels before sealing. The question text is in context and the extraction step is supplied. Not a deployed model API run, not independent of exposure at pretraining. Also measure practical review at 25% of 2B requests: choose the lowest gaps using identical cost comparator by hash. No tuning on results.'};
save('review_plan.json',plan);
const [mode,arg,limit]=process.argv.slice(2);
if(mode=='print'){for(let i=Number(arg);i<=Number(limit);i++){const {bare:b}=rows[i-1];console.log(i,b.sentences[0],'=>',b.claim)}}
if(mode=='mark'){const start=Number(arg);const marks=limit.replace(/\s/g,'');if(!/^[TFU]+$/.test(marks)||marks.length!==Math.min(rows.length-start+1,40))throw new Error('count '+marks.length);let a={};for(let i=0;i<marks.length;i++)a[rows[i+start-1].id]=marks[i];save('judge_'+start+'.json',a);console.log('sealed',start,start+marks.length-1,hash(JSON.stringify(a)))}
if(mode=='close'){let o={};for(let i=1;i<=rows.length;i+=40)Object.assign(o,JSON.parse(fs.readFileSync('judge_'+i+'.json','utf8')));if(rows.some(r=>!o[r.id])||Object.keys(o).length!==rows.length)throw new Error('incomplete');save('review_commit.json',{plan:hash(fs.readFileSync('review_plan.json')),marks:o});console.log('committed',rows.length,hash(fs.readFileSync('review_commit.json')));}
