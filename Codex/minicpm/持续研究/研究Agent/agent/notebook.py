"""One offline results page. Fixed numerical fields only, no incoming user text."""
from .common import *
from html import escape
def number(f):return format(f,',')
def pct(x):return f'{x:.2%}'
def table(cols,values):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+escape(str(v))+'</th>' for v in cols)+'</tr></thead><tbody>'+''.join(
        '<tr>'+''.join('<td>'+escape(str(v))+'</td>' for v in row)+'</tr>' for row in values)+'</tbody></table></div>'
def metric(title,value,sub):
    return '<article><span>'+title+'</span><b>'+value+'</b><small>'+sub+'</small></article>'
def bars(data):
    return ''.join('<div class="bar"><div>'+name+'</div><div class="track"><div style="width:'+f'{score*100:.3f}'+'%"></div></div><strong>'+pct(score)+'</strong></div>' for name,score in data)
def render(folder):
    if not all((OUT/v).exists() for v in ['meme/study/results.json','scope/constrained/results.json','capacity/results.json','multivalue/results.json','frontier/complete.json']):return
    m=read(OUT/'meme/study/results.json');memo={r['cfg']['mode']:r['score'] for r in m['holdout']}
    scope=read(OUT/'scope/results.json');extra=read(OUT/'scope/constrained/results.json');sel=read(OUT/'scope/constrained/choice.json')['selected']
    s0=read(OUT/'scope/selected.json')['selected']
    c=read(OUT/'capacity/results.json');z=c['groups']['all']
    scale=read(OUT/'multivalue/results.json')['scale_anchor_free']
    human=read(OUT/'meme/human_audit.json')['by_task']['all']
    end=OUT/'bemula/experiments/metrics.json';bm=read(end) if end.exists() else None
    a=scale['groups']['all'];t=memo['temporal'];base=memo['mix'];dates=read(OUT/'frontier/complete.json')
    out=[HEAD, '<header><p class="cap">动态记忆研究 &nbsp; / &nbsp; 本地实验记录</p><h1>撤回之后，Agent 还会用旧信息吗？</h1>',
      '<p>每个数字都来自已保存的运行记录。检索、回答、写入和复用分别计分，分母与判据不同。</p>',
      '<div class="cards">',
      metric('当前版本排第一',pct(a['main']['current@1']),'StaleBench 短名 · 2,904 题'),
      metric('变化记忆的六项均值',pct(t['macro']),'MEME · 本地文本评分'),
      metric('按版本失效省下的输入',pct(1-z['version']['input']/z['global']['input']),'和遇到改动就全清相比 · 模拟'),
      '</div></header><nav><a href="#read">检索与回答</a><a href="#memory">记忆变化</a><a href="#review">复核代价</a><a href="#cache">缓存</a><a href="#forget">撤回</a></nav>',
      '<section id="read"><p class="cap">01 &nbsp; 检索与回答</p><h2>找到新版之后，旧版仍会干扰回答</h2>',
      '<p>在 468 道英文短名问题上，下面三种方法给本机 7B 阅读的首条证据相同。改变后续证据，完整短答的命中数明显不同。</p>']
    rr=read(OUT/'readers/7b/metrics.json')['by_track']['full_corpus_anchor_free']['arms']
    out+=[table(['给模型的证据','答对 / 468','回答命中过期值','输入 Token','输出 Token'],[
       (l,rr[k]['exact'],rr[k]['stale'],number(rr[k]['input']),number(rr[k]['output'])) for k,l in
       [('no_suppression','五条，未剔除旧版'),('main','五条，抑制旧版'),('one','只给首条')]]),
       '<p class="note">换成更难的自然别名后，只给首条答对 337 题，主方案五条答对 339 题。截短上下文并非处处有效。</p>',
       '<details><summary>查看 2,904 个多值问题的取舍</summary>',
       table(['方法','当前排第一','过期排第一','新旧同在前五','不同值覆盖'],[(label,*[pct(a[k][field]) for field in ['current@1','stale_rate','contamination@5','value_recall']]) for k,label in [('baseline','简单规则'),('main','筛选后')]]),
       '<p>其中 468 个事实和前一批重叠。当前首条提高时，过期排第一也从 12 次增加到 42 次。英文登记句有固定格式，换一种表达可能失效。</p></details></section>',
       '<section id="memory"><p class="cap">02 &nbsp; MEME · 80 个保留情境</p><h2>哪个环节从时序信息中受益？</h2>',
       '<p>时序方法同时改变证据选择、排列和提示。六项等权，删除、级联和信息不足须先答对变化前的问题。下方为本地规则判分，未使用论文的外部模型裁判。</p>',
       bars([(label,memo[k]['macro']) for k,label in [('bm','词项'),('dense','稠密'),('mix','混合'),('temporal','时序')]]),
       table(['任务','混合','时序','净多答对'],[(l,str(base['count'][k]['pass_both'])+'/'+str(base['count'][k]['n']),str(t['count'][k]['pass_both'])+'/'+str(t['count'][k]['n']),
           f"{t['count'][k]['pass_both']-base['count'][k]['pass_both']:+d}") for k,l in [('ER','原文回忆'),('Agg','多条汇总'),('Tr','历史追踪'),('Del','删除'),('Cas','级联更新'),('Abs','信息不足')]]),
       f"<p>去掉删除题，其他五项均值差为 +3.17 个百分点。时序输入比混合多 {number(t['cost']['input']-base['cost']['input'])} 个 Token，输出少 {number(base['cost']['output']-t['cost']['output'])} 个。</p>",
       f"<p class='note'>本地评分器与作者公开人评在 {human['agree']}/{human['n']} 条可匹配样本上一致。此次对照仅覆盖其他系统的变化后回答。</p></section>",
       '<section id="review"><p class="cap">03 &nbsp; 中英操作范围 · 历史回放</p><h2>为少写错一次，能接受多漏掉几次？</h2>',
       '<p>以下模型都是同一个 7B。把错写和完全漏写的代价分开看。滑块只用于比较这两项损失，未计算其他动作错误、确认时间或 Token 费用，不能据此直接上线。</p>',
       '<form><label>题组 <select id="part"><option value="all">合计 112 条</option><option value="transfer">迁移 64 条</option><option value="regression">回归 48 条</option></select></label>',
       '<label>错写一次相当于漏写 <output id="factor">3</output> 次 <input id="weight" type="range" min="1" max="10" value="3" step="1"></label></form>',
       '<div class="scroll"><table><thead><tr><th>方法</th><th>写对</th><th>写错</th><th>完全漏写</th><th>转确认</th><th>两类损失 ↓</th></tr></thead><tbody id="pairs"></tbody></table></div>',
       '<p id="advice" class="note"></p><p>每一行的写对、写错、漏写与转确认不能简单相加。部分请求本来就不该写入。增加下限是看到第一轮失败后做的补充分析。</p></section>']
    data={}
    if (OUT/'reference/check/results.json').is_file():
        orig=read(OUT/'mention_chain/results.json')['metrics']
        new=read(OUT/'reference/check/results.json')['methods']
        out+=['<section id="names"><p class="cap">补充实验 &nbsp; 双语指代</p><h2>问前者还是后者，能否取到不同记录？</h2>',
         '<p>对每一对姓名，分别提出目标相反的问题。要在两个方向都找对当前版本，才算通过一对。第一组每个姓名对用中英文各问两次，第二组改用此前参与过拟合的验证语料及新的合成问句。请只在组内比较。</p>',
         table(['问题组','对象选择','当前排第一','双向均正确','过期排第一'],[(tag,name,pct(v.get('right',v.get('correct'))/v['n']),pct(v['both']/v.get('pair_n',v.get('pairs'))),v['stale']) for tag,name,v in [
         ('第一组 · 5,788 句','联合匹配',orig['joint']['all']),('第一组 · 5,788 句','否定规则',orig['negation']['all']),('第一组 · 5,788 句','对象判断器',orig['model']['all']),
         ('第二组 · 3,712 句','原判断器',new['prior']['all']),('第二组 · 3,712 句','最后一个位置词',new['last']['all']),('第二组 · 3,712 句','位置与否定',new['scope']['all'])]]),
         '<p class="note">第一组里，按前者或后者指定目标的 710 对中，没有一对两个方向都检索正确。第二组修复了部分规则，但仍有 44 次把过期版本排在首位。未验证真实自然对话。</p></section>']
    for group in ('transfer','regression'):
        choices=[(l,scope[group][k]) for k,l in [('direct','直接判断'),('byrow','逐行判断'),('committee','四取三'),(s0,'低成本复核')]]+[('加写入下限',extra[group]['methods'][sel])]
        data[group]=[[name,*[v[k] for k in ['good_write','bad_write','missed','held']]] for name,v in choices]
    out+=['<section id="cache"><p class="cap">04 &nbsp; 缓存 · 96 组模拟序列</p><h2>结果看起来一样，使用依据可能已经失效</h2>',
        table(['同样容纳 8 份回答','需重新计算','过期复用','输入 Token','输出 Token'],[(name,*[number(z[k][v]) for v in ['calls','unauthorized','input','output']]) for k,name in
          [('none','每次重算'),('global','改动即全清'),('version','来源版本失效'),('policy','版本加淘汰策略'),('text','仅凭文字，未通过')]]),
        '<p>按实际 Token 数回放 144,000 次模拟读取。停用期间 18,960 次请求直接拦下。仅凭文字复用会错过依据变化，不能把这一行当作节约方案。模拟结果不能推断耗时。</p>',
        '<details><summary>查看后续自动研究的验收记录</summary>',
        table(['轮次','候选','相对本轮起点','区间下界','带到下一轮'],[(r['wave'],r['tests'],f"{r['stats']['mean']:+.3%}",f"{r['stats']['ci'][0]:+.3%}",'是' if r['stats']['retain'] else '否') for r in (read(f) for f in sorted((OUT/'frontier').glob('wave-*/complete.json')))]),
        '<p>以输入加四倍输出衡量。各轮使用不同种子，起点可变，不能相加。'+dates['reason']+'。</p></details></section>',
        '<section id="forget"><p class="cap">05 &nbsp; BEMULA · 50 份合成对话</p><h2>一条撤回请求能否从头到尾都通过？</h2>']
    if bm:
        out+=[table(['方法','有效遗忘','无关保留','重新学习','稳健性','综合','整条通过'],[
           (n,*[pct(bm[k]['components'][t]) for t in ('efficacy','preservation','relearning')],pct(bm[k]['AR']),pct(bm[k]['score']),str(bm[k]['strict'])+'/135') for k,n in [('bm','词项检索'),('instruction','加入撤回提示'),('invalidate','检索前失效')]]),
           '<p>成绩为作者发布的离线 MockJudge 口径。对照分支需证明原信息曾可被取回。严格通过还要同时保留无关记忆并能重学。不同裁判与回答模型之间不能直接排位。</p>']
    else:out+=['<p>本页生成时还未完成全部预测，未计算分数。</p>']
    out+=['</section><footer>生成于 '+now()[:19].replace('T',' ')+' 日本时间。离线单页，不接收上传，也不调用任何在线服务。没有统一同条件榜单认证。<br>来源与实验边界见同目录研究报告。</footer></main><script>const d='+json.dumps(data,ensure_ascii=False).replace('<',r'\u003c')+';\n'+JS+'</script></body></html>']
    atomic(folder/'实验数据与取舍.html','\n'.join(out))
HEAD="""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>动态记忆研究 · 实验数据与取舍</title>
<style>
:root{color-scheme:light;--ink:#132b32;--accent:#086a60;--quiet:#4c636c;--line:#d5e3df}*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f0f5f3;font:16px/1.7 "Microsoft YaHei","Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums}main{max-width:1020px;margin:0 auto;padding:38px 26px}h1,h2,p{margin:0 0 14px}h1{font-size:clamp(26px,4.3vw,43px);line-height:1.35;letter-spacing:-.04em}h2{font-size:clamp(20px,3.4vw,27px);line-height:1.4}p,footer,small{color:var(--quiet)}.cap{font-size:13px;font-weight:700;color:var(--accent);letter-spacing:.09em}.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:25px}article{display:flex;flex-direction:column;background:#103941;color:white;border-radius:12px;padding:17px 20px}article:nth-child(2){background:#095a53}article small{color:#d6e8e6}article b{font-size:clamp(27px,3.8vw,38px);letter-spacing:-.03em}article span{font-size:14px}.scroll{overflow-x:auto;margin:18px 0}section{background:white;border:1px solid var(--line);border-radius:14px;margin:18px 0;padding:24px 29px;scroll-margin-top:24px}nav{display:flex;flex-wrap:wrap;gap:8px 23px;margin:22px 0}a,summary{color:var(--accent);font-weight:650;text-underline-offset:4px}table{width:100%;border-collapse:collapse;font-size:15px;white-space:nowrap;text-align:right}th,td{padding:10px 12px;border-bottom:1px solid var(--line)}th{background:#eaf3ef;font-weight:600}th:first-child,td:first-child{text-align:left}.note{background:#fcf3e5;border-left:3px solid #a85818;color:#643d13;padding:12px 16px;border-radius:0 7px 7px 0}label{display:flex;align-items:center;gap:8px;flex-wrap:wrap}form{display:flex;flex-wrap:wrap;gap:12px 30px}select{font:inherit;border:1px solid #a8bcb4;border-radius:6px;background:white;padding:3px 9px}input{accent-color:var(--accent)}output{font-weight:bold;color:var(--accent)}summary{cursor:pointer}details{margin:12px 0 2px}.bar{display:grid;grid-template-columns:55px 1fr 77px;gap:10px;align-items:center;font-size:14px;margin:7px 0}.track{background:#ebf1ef;height:12px;border-radius:4px;overflow:hidden}.track div{height:100%;background:#21796c}.bar strong{text-align:right}footer{font-size:13px;margin:25px 0 15px}@media(max-width:690px){main{padding:22px 12px}section{padding:18px 15px}.cards{grid-template-columns:1fr;gap:7px}article{padding:11px 16px;display:grid;grid-template-columns:1fr auto;align-items:center}article small{grid-column:1/3}th,td{padding:9px 8px}}@media print{body{background:white}main{padding:0}section,article{break-inside:avoid}nav{display:none}article{background:white!important;color:var(--ink);border:1px solid var(--line)}article small{color:var(--quiet)}}
</style></head><body><main>"""
JS="""const part=document.getElementById('part'),weight=document.getElementById('weight'),table=document.getElementById('pairs');
function redraw(){
 const x=part.value==='all'?d.transfer.map((r,i)=>r.map((v,j)=>j?v+d.regression[i][j]:v)):d[part.value];
 document.getElementById('factor').textContent=weight.value;table.replaceChildren();
 for(const row of x){const tr=document.createElement('tr');for(const v of [...row,row[2]*Number(weight.value)+row[3]]){const td=document.createElement('td');td.textContent=v;tr.appendChild(td)}table.appendChild(tr)}
 document.getElementById('advice').textContent='四取三在本组写对 '+x[2][1]+' 次，写错 '+x[2][2]+' 次，完全漏掉 '+x[2][3]+' 次。零误写来自没有执行写入。';
}part.addEventListener('change',redraw);weight.addEventListener('input',redraw);redraw();"""
if __name__=='__main__':render(Path(sys.argv[1]))
