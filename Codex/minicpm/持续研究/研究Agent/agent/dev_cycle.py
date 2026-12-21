from .common import *
from .registry import Journal,monitor,publish,brief
from .research import *
def track_table():
    body=['| 验证配置 | 已完成候选 | 选型题数 | 首条为当前版本 | 前五含当前记录 | 新旧并存 | 暂选策略 |',
          '|---|---:|---:|---:|---:|---:|---|']
    for k in TRACKS:
        p=OUT/'dev'/k/'history.jsonl'
        if not p.exists():continue
        hist=rows(p);b=progress(hist)
        body.append('| {} | {} | {} | {:.2%} | {:.2%} | {:.2%} | {} |'.format(k,len(hist),b['n_queries'],b['accuracy'],b['coverage'],b['conflicts'],b['name']))
    return '\n'.join(body)
def develop(until):
    with single_lock(OUT/'controller.lock'):
        j=Journal()
        def hook(track,record,leader):
            j.add('trial',track=track,ordinal=record['ordinal'],cfg=record['cfg'],reason=record['why'],best=leader)
            monitor(OUT,dict(phase='development',track=track,progress=leader,pid=os.getpid(),event_hash=j.last))
            if record['new_best'] or record['ordinal']%5==0:
                publish(OUT,brief('持续研究 · 验证中',record['why']+'。本页只显示选型分区。',track_table()))
        j.add('start',task='StaleBench development',finish=until)
        for k in TRACKS:
            path=OUT/'dev'/k/'history.jsonl'
            if path.exists():
                previous={(x['detail']['track'],x['detail']['ordinal']) for x in j.entries if x['event']=='trial'}
                h=rows(path)
                for i,x in enumerate(h):
                    if (k,x['ordinal']) not in previous:hook(k,x,progress(h[:i+1]))
            result=run_dev(k,until,hook)
            if result is None:
                j.add('paused',reason='stop or budget')
                monitor(OUT,dict(phase='paused',pid=os.getpid()));return
            j.add('candidate_selected',track=k,choice=result)
        monitor(OUT,dict(phase='development_complete',pid=os.getpid(),event_hash=j.last))
        publish(OUT,brief('持续研究 · 已完成候选比较','新旧并存指前五条里同时引用当前和已经过时的版本。这里是选型结果，尚未揭晓最终测试成绩。',track_table()))
if __name__=='__main__':
    low_priority();develop(time.time()+3600)

