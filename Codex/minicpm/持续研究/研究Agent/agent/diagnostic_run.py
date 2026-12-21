"""End-to-end, paired synthetic memory evaluation. Never calls a network API."""
from .common import *
from .bemula_rank import BD,DIR,ARMS
from .inference import run_jobs,Pause,ResourcesBusy
from .registry import Journal,publish,brief,monitor
from .paced import Paced
import time,sys
def run(gen,deadline):
    path=DIR;cal=read(path/'prepared.json')
    assert cal['inputs']==sha(BD/'inputs.json') and cal['code']==sha(ROOT/'agent/bemula_rank.py') and cal['protocol']==sha(ROOT/'BEMULA.md')
    j=Journal(path/'journal')
    params=dict(input=sha(path/'prepared.json'),model=gen.meta,source=sha(Path(__file__)),score=sha(ROOT/'agent/bemula_metric.py'),
       generation=sha(ROOT/'agent/inference.py'),limit=36,batch=8)
    if (path/'frozen.json').exists():assert params==read(path/'frozen.json')
    else:
        save(path/'frozen.json',params);j.add('frozen',hash=sha(path/'frozen.json'))
    entries={};work={};plans={}
    for arm in ARMS:
        file=path/'queues'/(arm+'.jsonl.gz');assert cal['manifest'][arm]['hash']==sha(file)
        plans[arm]=rows(file)
        assert len(plans[arm])==len({x['id'] for x in plans[arm]})==2922
        for r in plans[arm]:
            if r['handled']:continue
            k=r['pid'];assert k==digest([r['world'],r['msgs']])
            if k in entries:assert entries[k]==r['msgs']
            entries[k]=r['msgs']
    queue=sorted(entries.items())
    def hook(v):
        monitor(path,dict(phase='predict',**v))
        publish(OUT,brief('持续研究 · 自主撤回对照',f"已经完成 {v['completed']:,} / {v['total']:,} 个不重复输入，按本段速度约余 {int(v['remaining_s']/60)+1} 分钟。",'使用公开合成任务和本机模型。全部预测保存后，才用离线值匹配规则评分。'))
    answers=run_jobs(gen,queue,path/'model',36,8,deadline,dict(lock=sha(path/'frozen.json')),hook)
    output={}
    for tag,requests in plans.items():
        result=[]
        for r in requests:
            if r['handled']:
                o=dict(tokens=0,output=0,capped=False,answer='UNKNOWN')
            else:
                a=answers[r['pid']];o={k:a[k] for k in ('tokens','output','capped','answer')}
            result.append({k:v for k,v in r.items() if k!='msgs'}|o)
        file=path/'outputs'/(tag+'.jsonl.gz')
        write_rows(file,result);output[tag]=sha(file)
    save(path/'sealed.json',dict(answers=output,lock=sha(path/'frozen.json'),finish=now()))
    j.add('submitted',digest=sha(path/'sealed.json'))
    from .bemula_metric import summary
    out=summary()
    save(path/'complete.json',dict(when=now(),metrics=sha(path/'metrics.json'),raw_inputs=len(queue)))
    j.add('graded',digest=sha(path/'metrics.json'))
    monitor(path,dict(phase='complete',job='BEMULA'))
if __name__=='__main__':
    low_priority()
    try:
        if not (DIR/'complete.json').is_file():
            with single_lock(OUT/'gpu.lock'):
                g=Paced(sys.argv[1],'7b',sys.argv[2])
                run(g,float(sys.argv[3]))
    except (Pause,ResourcesBusy) as e:print('paused',e,flush=True);sys.exit(75)

