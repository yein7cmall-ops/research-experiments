const el=id=>document.getElementById(id),d=JSON.parse(el('data').textContent);
const opt=(id,name)=>'<option value="'+id+'">'+name+'</option>';
const tags=['direct','base_native','lora_native','lora_trained_head'],names=['原版直接生成','原版＋记忆程序','同程序＋LoRA','完整微调方案'];
const tr=(cols,hi=false)=>'<tr'+(hi?' class="hl"':'')+'>'+cols.map(x=>'<td>'+x+'</td>').join('')+'</tr>';
const n=x=>x.toLocaleString('zh-CN'),pct=(a,b)=>(a*100/b).toFixed(1)+'%';
el('matrix').innerHTML=tags.map((k,i)=>tr([names[i],...['old','probe','nli'].map(s=>{const v=d.m[k][s];return v.exact+'/'+v.n+' · '+pct(v.exact,v.n)})],i===1||i===2)).join('');
el('writes').innerHTML=tags.map((k,i)=>{const v=d.m[k].old;return tr([names[i],v.good,v.bad,v.miss,v.correctAsk+'/'+v.neededAsk,n(v.input)],i===3)}).join('');
function showCross(){
 const key=['weight','prompt','head'].map(k=>el(k).value).join('_'),x=d.cross[key],v=x.old;
 el('ab').innerHTML='<div class="row"><b>旧题答对</b><span class="num">'+v.exact+' / 192　'+pct(v.exact,192)+'</span></div><div class="row"><b>拟写质量</b><div>写对 '+v.writeOk+'　误写 '+v.falseWrite+'　完全漏写 '+v.noWrite+'</div></div><div class="row"><b>输入量</b>'+n(v.input)+' Token</div><div class="row"><b>其他两组</b>澄清 '+x.probe.exact+'/48　·　XNLI '+x.nli.exact+'/48</div>';
}
for (const k of ['weight','prompt','head'])el(k).onchange=showCross;
showCross();
const cond={alone:'无前文',neutral:'中性前文',positive:'肯定别的对象',negative:'否定别的对象'};
const arms={base_native:'原版原生词表',lora_native:'LoRA 原生词表',full:'LoRA 配短提示和分类头'};
const ch={T:'支持',F:'反驳',U:'证据不足'};
let which='negative';
const sceneIds=['17',...Array.from({length:16},(_,i)=>String(i+1).padStart(2,'0'))];
el('scene').innerHTML=sceneIds.map(k=>opt(k,(k==='17'?'原题 P07a':k)+' · '+d.inputs[k+'-generic-alone'].h)).join('');
function showNoise(){
 const id=el('scene').value+'-'+el('wording').value+'-'+which, pair=d.inputs[id];
 el('context').innerHTML=Object.entries(cond).map(([k,v])=>'<button data-ctx="'+k+'" aria-pressed="'+(k===which)+'">'+v+'</button>').join('');
 el('noise').innerHTML='<div class="q"><b>判断命题　</b>'+pair.h+'</div><div class="e">'+pair.e+'</div><p class="note">本题的目标状态仍然未知，正确答案是“证据不足”。</p>'+Object.entries(arms).map(([a,n])=>{const s=d.guess[a][id];return '<div class="row"><span>'+n+'</span><div><span class="chip '+(s==='U'?'good':'wrong')+'">'+ch[s]+'</span>　'+(s==='U'?'应追问':'会把未知误判为'+(s==='F'?'否定':'肯定'))+'</div></div>'}).join('');
}
el('context').onclick=e=>{if(e.target.dataset.ctx){which=e.target.dataset.ctx;showNoise()}};
el('scene').onchange=el('wording').onchange=showNoise;showNoise();
el('noiseCounts').innerHTML=Object.keys(arms).flatMap(a=>['explicit','generic'].map(t=>tr([arms[a]+' · '+(t==='explicit'?'明确':'笼统'),...Object.keys(cond).map(k=>sceneIds.slice(1).filter(id=>d.guess[a][id+'-'+t+'-'+k]==='U').length+'/16')],a==='full'&&t==='generic'))).join('');
function update(first){
 const f=el('filter').value;
 const ids=d.chains.map((p,i)=>{let a=p.base.at(-1)===p.path.at(-1),b=p.lora.at(-1)===p.path.at(-1);return ((f==='all')||(f==='lost'&&a&&!b)||(f==='gain'&&b&&!a)||(f==='lucky'&&b&&p.path.join('|')!==p.lora.join('|')))?i:-1}).filter(x=>x>=0);
 el('chainID').innerHTML=ids.map(i=>opt(i,d.chains[i].id)).join('');
 if(first)el('chainID').value=d.chains.findIndex(x=>x.id==='00-4-D');
 trace();
}
function trace(){
 const x=d.chains[Number(el('chainID').value)],z=[['参考路径','path'],['原版','base'],['加 LoRA','lora']];
 const html=z.map(([name,key])=>'<div class="row"><b>'+name+'</b><div class="path">'+x[key].map((v,i)=>'<span class="'+(v!==x.path[i]?'wrong':'')+'">'+v+'</span>').join(' → ')+'</div></div>').join('');
 const diff=x.lora.findIndex((v,i)=>v!==x.path[i]);
 el('trace').innerHTML=html+'<p class="note" style="margin:14px 0 0">'+(diff<0?'加载 LoRA 后每一步都对。':'加载 LoRA 后，第一次偏离在第 '+diff+' 步。应选 '+x.path[diff]+'，实际选了 '+x.lora[diff]+'。')+' 当前筛选共 '+el('chainID').options.length+' 题。</p>';
 el('source').textContent=x.question;
}
el('filter').onchange=()=>update(false);el('chainID').onchange=trace;
el('nextCase').onclick=()=>{const s=el('chainID');s.selectedIndex=(s.selectedIndex+1)%s.options.length;trace()};
update(true);
