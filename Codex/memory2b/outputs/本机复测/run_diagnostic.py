"""Local read-only MiniCPM test. Reads question text only. This uses the existing research project."""
from pathlib import Path
import sys, os, json, hashlib, secrets, time

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get("MEMORY_PROJECT", Path.home() / 'Documents/Codex/2026-12-12/mimoai-v3-20-agent-12-28'))
sys.path.insert(0, str(PROJECT / 'work/renew/third'))
from lab import P, T, R, basic, sha, low_priority, single_lock
from runtime import Readout
from values_live import Meter
from parse_turns import execute, to_fact
import permission, router, value
from split_reader import evidence
from safe_preview import conservative

def make_decision(view, result):
    if view['status']=='READ':
        action, cells=execute(view, result['relation'], result['allowed'])
    else:
        action, cells=execute(view)
    return dict(action=action,target=cells[0] if cells else None,values={})

def run_one(row, mode, lookup):
    form=row['form']
    changed=None
    if form=='pair':
        text,_,why=evidence(row['h'],row['e'],row['alias'])
        view={'status':'READ','target':row['target'],'e':text,
              'rule':dict(h=row['h'],yes=row['rule'][0],no=row['rule'][1]),'refs':{},'history':[]}
    elif form=='fields':
        view,changed=value.parse(row['lines'])
        why=changed.get('reason')
        if view['status']=='READ' and row.get('aliases'):
            text,route=conservative(view['rule']['h'],view['e'],row['aliases'])
            view=dict(view,e=text)
            why=route['mode']
    else:
        parse=permission.parse if mode=='guard' else router.parse
        view,why=parse(row['lines'])
    result=lookup(to_fact(view)) if view['status']=='READ' else None
    output=make_decision(view,result) if changed is None else value.render(view,changed,result)
    if changed is not None and output['action']=='WRITE':
        calendar=value.Calendar(value.initial())
        if calendar.preview('diagnostic',output) is None:
            output=dict(action='ASK',target=None,values={})
    return dict(answer=output,state=view['status'],rule=view['rule'],evidence=view['e'],target=view['target'],
                reason=why,refs=view['refs'],events=view['history'],fields=changed,reader=result)

def run(dataset,modes):
    low_priority()
    with single_lock(P/'gpu.lock'):
        engine=Readout(arm='contrast_1214')
        meter=Meter(engine)
        cached={}
        def lookup(pair):
            if pair['id'] not in cached:
                cached[pair['id']]=meter(pair)
            return cached[pair['id']]
        records={}
        for i,row in enumerate(dataset,1):
            key=row['case']
            if key in records:raise ValueError('题号重复')
            records[key]={mode:run_one(row,mode,lookup) for mode in modes}
            if i%20==0:print(f'{i}/{len(dataset)} · 2B 调用 {meter.calls}',flush=True)
        source=[T/'permission.py',T/'router.py',T/'runtime.py',T/'value.py',T/'safe_preview.py',P/'parse_turns.py',Path(__file__)]
        return dict(records=records,model='MiniCPM5-2B',weight=engine.version,files={p.name:sha(p) for p in source},
                    calls=meter.calls,tokens=meter.tokens,mode=list(modes),created=time.strftime('%Y-%m-%d %H:%M:%S'))

def pilot():
    path=HERE/'probe_input.json'
    assert sha(path)=='62304f5e6dfdae56b606ae44e091aa26599a40f6e3be0e5edda4182e3750c583'
    rows=json.loads(path.read_text(encoding='utf8'))
    for item in rows:
        group=item['case'][0]
        item['form']='fields' if group in ('D','F') else 'pair' if group=='E' else 'simple'
    results=run(rows,('guard','routed'))
    results['input_sha']=sha(path)
    (HERE/'machine_predictions.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    print('completed',len(rows),results['calls'],results['tokens'])

def from_file(path):
    payload=json.loads(path.read_text(encoding='utf-8-sig'))
    if payload.get('schema')!='memory-questions-1':raise ValueError('请选择诊断台导出的本机题包 JSON')
    data=payload['items']
    if not 1<=len(data)<=2000:raise ValueError('题目数量应为 1 至 2000')
    for row in data:
        if row['form'] not in ('simple','fields','pair'):raise ValueError('当前程序只处理记忆预览题')
    result=run(data,('routed',))
    result['input_sha']=sha(path)
    result['pack']=payload['pack']
    dest=path.with_name('MiniCPM_'+time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(2)+'.jsonl')
    with dest.open('x',encoding='utf8') as f:
        for key,record in result['records'].items():
            raw=record['routed']
            f.write(json.dumps(dict(id=key,**raw['answer'],trace=raw,pack=result['pack'],weight=result['weight']),ensure_ascii=False)+'\n')
    return dest
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--pilot':pilot()
    elif len(sys.argv)>1:print(from_file(Path(sys.argv[1])))
    else:
        from tkinter import Tk, filedialog, messagebox
        window=Tk()
        window.withdraw()
        chosen=filedialog.askopenfilename(title='选择诊断台导出的本机题包',filetypes=[('本机题包','*.json')])
        if chosen:
            try:
                dest=from_file(Path(chosen))
                messagebox.showinfo('完成',f'答卷已保存在题包旁边。请回到诊断台导入。\n{dest}')
            except Exception as exc:messagebox.showerror('复测未完成',str(exc))
