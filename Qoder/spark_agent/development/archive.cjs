'use strict';
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const file=k=>path.resolve(__dirname,k),read=k=>fs.readFileSync(file(k)),hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const digest=k=>hash(read(k)),json=k=>JSON.parse(read(k)),mean=a=>a.reduce((x,y)=>x+y,0)/a.length;
function retain(name,o){
 const text=JSON.stringify(o,(k,v)=>{if(typeof v==='number'&&!Number.isFinite(v))throw Error('nonfinite: '+k);return v;},2)+'\n';
 if(fs.existsSync(file(name)))assert.equal(digest(name),hash(text),name+' changed');
 else fs.writeFileSync(file(name),text,{flag:'wx'});
 return hash(text);
}
function plan(name,sources,spec){
 const k=name+'_plan.json';const design={...spec,pins:Object.fromEntries([...sources,'archive.cjs'].map(f=>[f,digest(f)]))};
 if(process.argv[2]==='lock'){console.log('pre-run',name,retain(k,design));return false;}
 assert.deepEqual(json(k),design);return true;
}
function save(name,results){const k=name+'_results.json';console.log(name,retain(k,{plan:digest(name+'_plan.json'),...results}));}
const paired=a=>({mean:mean(a),up:a.filter(x=>x>1e-12).length,down:a.filter(x=>x< -1e-12).length,equal:a.filter(x=>Math.abs(x)<=1e-12).length});
module.exports={file,read,json,digest,hash,mean,retain,plan,save,paired};
