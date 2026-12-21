"""A mechanical renderer. It cannot add any motive or conclusion beyond a matched device record."""
from protocol import D,need,send,response,seal,snapshot,decode,scope,explain
from pathlib import Path
import json,sys,hashlib


def confirm(events,proof):
    need(proof['protocol']=='BLAB2' and proof['history_sha']==seal(events),'wrong evidence version')
    op=proof['operation'];q=proof['scope'];frames=proof['frames'];need(op in (3,5) and len(q)==11 and all(q[k] for k in (0,1,6,7)) and not any(q[8:]),'invalid scope')
    if op==5:need(q==scope(q[0],q[1],q[6],q[7]),'directed comparison')
    rows=snapshot(events,q[7]);need(proof['rows']==[e['id'] for e in rows] and len(frames)==len(rows)+4,'wrong source list')
    first=bytes.fromhex(frames[0][0]);pairs=[(0,first[4:15]),(1,bytes(11))]+[(2,e['record']) for e in rows]+[(op,q)]*2;answers=[]
    for i,((tx,rx),(command,payload)) in enumerate(zip(frames,pairs,strict=True)):
        req=bytes.fromhex(tx);need(req==send(command,(first[3]+i)%256,payload),'different request')
        a=response(req,bytes.fromhex(rx))
        if i==0:need(a[5:]==payload,'board nonce')
        elif i==1:need(a==bytes(16),'reset')
        elif i<len(rows)+2:need(a==bytes([i-1])+bytes(4)+bytes(payload),'event')
        else:answers.append(a)
    need(answers[0]==answers[1],'unstable result')
    raw=answers[0];observed=decode(raw,rows) if op==5 else explain(raw,rows)
    need(observed==proof['result'],'statement differs from frame')
    return observed,rows


def render(proof,events,lexicon):
    result,rows=confirm(events,proof);q=proof['scope'];byid={r['id']:r['record'] for r in rows}
    fields=lexicon['columns'];vocab=lexicon['vocabulary']
    def text(k,v):return vocab.get(fields[k],{}).get(str(v),fields[k]+'#'+str(v))
    facts=[]
    if proof['operation']==5:
        for item in result['tested']:
            if item['status']!='insufficient_alone':continue
            a,b=item['witness'];x,y=byid[a],byid[b];indices=[i+3 for i in range(3) if item['mask']&(1<<i)]
            need(x[:2]==y[:2]==q[:2] and x[6]==y[6]==q[6] and x[2]!=y[2] and x[10]!=y[10],'inapplicable contrast')
            need(all(x[k] and x[k]==y[k] for k in indices) and (x[8]!=y[8])==item['different_groups'],'bad antecedent')
            common='、'.join(text(k,x[k]) for k in indices);labels=(text(2,x[2]),text(10,x[10]),text(2,y[2]),text(10,y[10]))
            facts.append({'kind':'refuted','scope':[q[k] for k in (0,1,6,7)],'mask':item['mask'],'sources':[a,b],
             'text':f'仅凭“{common}”还不能确定{ text(1,q[1]) }。{labels[0]}：{labels[1]}；{labels[2]}：{labels[3]}。',
             'scope_note':'两个不同来源组' if item['different_groups'] else '同一组陈述中的对照，不是两次独立验证'})
        ab=result['different_periods_not_a_conflict']
        if ab:
            u,v=sorted(ab,key=lambda k:byid[k][6]);x,y=byid[u],byid[v]
            need(x[:6]==y[:6] and all(x[:6]) and x[:2]==q[:2] and x[6]!=y[6] and q[6] in (x[6],y[6]) and x[10]!=y[10],'bad temporal pair')
            facts.append({'kind':'change','sources':[u,v],'text':f'{text(2,x[2])} · {text(1,x[1])}：{text(6,x[6])}为“{text(10,x[10])}”，{text(6,y[6])}为“{text(10,y[10])}”。只说明两个时段，不推断原因。'})
    elif result['status'] in ('reported','hypothesis'):
        direct=result['status']=='reported';level=result['degree'];ids=result['evidence'];support=[byid[k] for k in ids]
        need(support and all(e[:2]==q[:2] and e[6]==q[6] and e[-1]==level for e in support),'bad support')
        if direct:need(all(e[2:6]==q[2:6] and all(q[2:6]) for e in support),'not a direct observation')
        else:
            term=result['example_mask'];indices=[k+2 for k in range(4) if (1<<k)&term]
            need(indices and len({e[8] for e in support})>=2 and len({e[2] for e in support})>=2,'no transfer evidence')
            need(all(e[k]==q[k] and q[k] for k in indices for e in support),'support scope')
            need(any(byid[k][-1]!=level for k in result['outside']),'no opposite')
        facts.append({'kind':result['status'],'sources':ids,'text':('已有陈述' if direct else '待验证推测')+'：'+text(1,q[1])+' · '+text(10,level),'ticks':None if direct else result['first_spike']})
    else:facts.append({'kind':result['status'],'text':'记录相互冲突，暂不判断。' if result['status']=='conflict' else '没有足够依据。'})
    return facts


def offline():
    from test import packets,history,audit
    recorded=json.loads((D/'counter_simulation.json').read_bytes());wire=recorded['rx'];need(audit(wire)==recorded['results'],'independent logic check failed')
    setup=json.loads((D.parent/'replay/contexts.json').read_bytes());rows=history()
    lex={'columns':['主体','关系','对象','操作类型','涉及系统','设备条件','经历时段','获知时间','来源','性质','选择'],
         'vocabulary':{'对象':{str(x['x'][0]):x['setting'] for x in setup['reports']},'操作类型':setup['class'],'涉及系统':setup['system'],'设备条件':setup['state'],'关系':{'7':'由谁来做'},'选择':{'1':'本人负责','3':'交给助手'}}}
    log=[];offset=0
    for name,bank,q,ops in packets():
        if name=='prefix7':
            for n,(op,v) in enumerate(ops):log.append([send(op,(n+offset)%256,v).hex(),wire[n+offset]])
            break
        offset+=len(ops)
    proof=dict(origin='simulation',protocol='BLAB2',operation=5,scope=q,history_sha=seal(rows),rows=[r['id'] for r in rows],frames=log,result=recorded['results']['prefix7'])
    locked=seal(proof);statements=render(proof,rows,lex)
    return {'source':'历史分工的 RTL 仿真，不是实板或本人盲测','digest':locked,'proof':proof,'lexicon':lex,'events':rows,'statements':statements}

if __name__=='__main__':
    if len(sys.argv)==1:
        data=offline();path=D/'example.json'
        if path.exists():need(data==json.loads(path.read_bytes()),'receipt changed')
        else:
            with path.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
        print(data['source'],data['digest']);print(json.dumps(data['statements'],ensure_ascii=False))
    else:
        raw=json.loads(Path(sys.argv[1]).read_bytes());proof=raw['proof'];need(seal(proof)==raw['digest'] and proof['origin']=='serial','not an intact UART record')
        lex=json.loads((D.parent/'episodes.json').read_bytes());print('仅检查记录内部一致性，文件本身不能认证实板来源。');print(json.dumps(render(proof,lex['episodes'],lex),ensure_ascii=False))
