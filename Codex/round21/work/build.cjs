const fs=require('node:fs'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const root='work/experiment/run/',raw=f=>fs.readFileSync(root+f,'utf8'),read=f=>JSON.parse(raw(f+'.json')),sha=f=>crypto.createHash('sha256').update(fs.readFileSync(root+f)).digest('hex');
let moments=read('moments'),more=read('further_out'),other=read('other'),counter=read('counter_out'),extra=read('completions'),first=read('live_out'),plan=read('plan21'),results=read('results21'),turns=read('turns'),probe=read('probe_plan'),controls=read('controls');
for(const [f,h] of Object.entries({...read('final_lock').inputs,...plan.files})) assert.equal(sha(f),h);
for(const [f,h] of Object.entries({live_lock:first.lock,further_lock:more.plan,counter_lock:counter.lock,final_lock:extra.plan,plan21:results.lock,probe_plan:controls.lock,results21:controls.main}))assert.equal(sha(f+'.json'),h);
assert.equal(probe.script,sha('probe.py'));assert.equal(probe.main,results.lock);
let n=0,cuts=0;
for(const m of moments){
 const k=m.id;
 m.responses={...first.data[k],ref:{text:m.ref},chat:counter.conversation[k]};
 for(const a of plan.arms){
   const out=results.data[k][a];assert.equal(out.length,2);
   out.forEach((v,i)=>{let tmp=read('cache21/'+k+'_'+a+'_'+i);assert.equal(tmp.lock,results.lock);assert.deepEqual(tmp.value,v);assert(v.text);n++;cuts+=+v.truncated});
 }
 assert.equal(results.data[k].context[0].prompt_sha,results.data[k].lora[0].prompt_sha);
}
assert.equal(n,64);assert.equal(Object.keys(controls.suffix).length,8);
for(const [k,r] of Object.entries(controls.walk))for(const a of plan.arms)assert.deepEqual(r[a],k==='original'?results.data.walk[a][0]:read('probe/'+k+'_'+a).v);
for(const m of moments)assert.deepEqual(controls.suffix[m.id],read('probe/suffix_'+m.id).v);
for(const [id,val] of Object.entries(extra.longer)){
 const [k,a]=id.split('_');const dest=more.messages[k]||moments.find(v=>v.id===k).responses;
 assert(val.match&&val.text.startsWith(dest[a].text.replace(/�$/,'')));dest[a]=val;
}
let D={moments,more,other,counter,action:extra.policy,rule:extra.rule,turns,results:results.data,probe,controls,cuts,comments:{
 learn:'写成行动时，笔记里终于分清了谁先探索。真正换到摄影，回答却又把观察任务交给了用户。要看下一步谁在做事。',
 care:'几种写法都建议停下比价。这里单看最终结论，分不出哪条笔记更有用。',
 project:'带着旧猜测时，模型把“刷分”的比喻写成了用户目标。去掉猜测后，笔记更接近原意，后面的建议仍然停留在继续优化。'
}};
let js=raw('site.js').replace(/const pages=.*?;/,"const pages={again:'两轮续聊',probe:'追查原因',blind:'首轮盲看',shift:'笔记与分工',gate:'写入前的追问',actual:'项目原话',how:'测试说明'};")
.replace("liveSetup();how();show('blind',false)","setup21();how();show('again',false)")
.replace("if(b.dataset.reply){startFollow(D.moments[index].id,b.dataset.reply);show('again')}","if(b.dataset.reply){jump21(D.moments[index].id,b.dataset.reply)}")
.replace("['lora','base','context','chat'].includes(k)","['lora','product','context','chat'].includes(k)")
.replace('接着这句聊','看此设置的续聊').replaceAll('本次助手 · 新写','上轮助手 · 示范').replaceAll('根据当前可见对话另写的示范','上轮根据可见对话另写的示范')
.replace('你刚才这段话','此前的长消息').replaceAll('本次长消息摘录','上轮长消息摘录').replace('我在这里也犯过类似的错','回看上轮的选择').replace('这是本次助手回看项目后的回应。','这是上轮助手回看项目后的回应。').replace('上次我在这个窗口的原回复','此前助手的原回复').replace('三次独立续聊','三种纠正场景');
js+='\n'+fs.readFileSync('work/view.js','utf8')+'\n'+fs.readFileSync('work/probeview.js','utf8');
let html=raw('page.html').replace('<title>这句话，怎么接？ · 本机对话回放</title>','<title>拾忆 2B · 纠正之后的两轮对话</title>')
.replace('<h1>这句话，怎么接？</h1>','<h1>说错以后，它能改过来吗？</h1>')
.replace(/<p class="lead">.*?<\/p>/,'<p class="lead">从拾忆上轮的回复接着聊。8 段对话，4 种设置，64 条新回复，另加 20 条对照。</p>')
.replace('对话回放</div>','拾忆 2B　/　对话复测 21</div>').replace('仅本机可见 · 含私人片段','离线回放 · 含私人对话')
.replace('<section id="blind"','<section id="probe" class="stack" hidden></section><section id="blind"').replace('刷新即清除临时选择与续聊内容。','刷新后清除盲看选择。')
.replace("connect-src 'self'","connect-src 'none'").replace('__LOCAL_KEY__','')
.replace('</style>','.tabs button.on{background:transparent;color:#175e55;border-bottom-color:#175e55}.lead{max-width:100%}.origin{border-left:3px solid #d3b28e;padding-left:14px}.comparebox select{width:100%;font-weight:600;color:#175e55}.comparebox .said{font-size:15px}.inset{background:#f1f5f1;padding:12px 15px;border-radius:10px;font-size:15px;white-space:pre-wrap;overflow-wrap:anywhere}.comparebox{align-items:stretch}.card details{overflow-wrap:anywhere}.card summary{color:#275851}.rail{grid-template-columns:132px minmax(0,1fr)}.tabs button{padding:10px 15px}.full{width:100%}.firstnote{font-size:15px}.firstnote b{display:block;margin-bottom:3px}.oneline{font-size:14px;font-weight:600;margin:16px 0 7px;color:#48685e}.quote21{font-size:15px;white-space:pre-wrap;line-height:1.8;margin-top:6px}.readout{margin-top:8px}.tabs{margin-bottom:17px} @media(max-width:730px){.rail{grid-template-columns:1fr}.tabs button{padding:10px}.pairControls .actions{justify-content:start}.firstnote{font-size:14px}.comparebox .said{font-size:15px}.card{padding:16px}} </style>')
.replace('__DATA__',()=>JSON.stringify(D).replaceAll('<','\\u003c')).replace('__JS__',()=>js);
fs.writeFileSync('outputs/拾忆2B_纠正之后.html',html);console.log('checked',n,'cuts',cuts,'size',html.length);
 


