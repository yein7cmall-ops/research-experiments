"""Set the second proposal on the now-open 240 previous stress tests, never on x2."""
import sys,time,gzip,hashlib
from pathlib import Path
from extract import get,load,ROOT,stable,sha,emit
from memory2b import Memory,MiniCPM,normalize
from memory2b.risk import softmax
from learn_write import CONTROL
from write_guard import GuardedMemory
from collect_write import exercise,verify_program
from record_mode import RecordMemory,bind,bare
def fit():
    z=load(ROOT/'x_predictions.json.gz');gold=get(ROOT/'x_gold.json');grid=[];best=None
    assert len(z)==240
    for i in range(21):
        t=i/20;removed=[d for d in z if d['base']['action']=='WRITE' and d['bare']['tag']!='T' and d['bare']['gap']>=t]
        bad=sum(gold[d['id']]['gold']!='WRITE' for d in removed)
        lost=len(removed)-bad
        grid.append(dict(t=t,stopped=bad,blocked_good=lost))
        if best is None and bad and not lost:best=i
    assert best is not None
    return dict(cutoff=min(1.,(best+1)/20),first_passing=best/20,steps=grid,dev=sha(ROOT/'x_unseal.json'))
def record_replay(item,p,mode):
    q=item['q'];meta=item['bare'];lang=q['lang'];a=q['target'];b=q['other']
    prefix=q['sentences'][0]
    first=prefix.startswith(bind(a,'',lang));order=[a,b] if first else [b,a]
    ss={a:meta['sentences'][0],b:meta['claim']}
    assert [bind(owner,ss[owner],lang) for owner in order]==q['sentences']
    reads=[];available=list(p['reads']) if mode=='verify' else []
    def read(x):
        if available:
            t=available.pop(0);assert t['q']==x;res=t['response']
        else:
            assert meta==x
            res=p['bare']
        reads.append(res);return res
    with RecordMemory(':memory:',read) as db:
        scope=item['id'];db.set_permission(scope,True)
        mapping={label:'source'+str(i) for i,label in enumerate(order)}
        for label,k in mapping.items():db.remember(scope,k,ss[label])
        db.remember(scope,'other',True)
        res=db.propose_record(scope,'result',True,owner=a,claim=meta['claim'],records=mapping,lang=lang,mode=mode,auto_commit=True)
        got=db.get(scope,'result');v=res.get('detail',{})
        if res['action']=='COMMITTED':assert got and got['value'] is True
        else:assert got is None
        act='WRITE' if got else res['action']
        if got:
            db.remember(scope,mapping[a],ss[a]+' (new)')
            assert db.get(scope,'result') is None
        assert db.get(scope,'other')['value'] is True
        cost=sum(z['tokens'] for z in reads)
        if 'record_audit' in res:assert cost==res['record_audit']['total_input_tokens']
        return dict(action=act,reason=v.get('reason',res.get('reason')),tokens=cost,calls=len(reads))
def collect():
    verify_program();manifest=get(ROOT/'x2_manifest.json')
    assert manifest['plan']==sha(ROOT/'cycle2_plan.json') and manifest['input']==sha(ROOT/'x2_input.json')
    program={p.name:sha(p) for p in (ROOT/'memory2b').glob('*') if p.is_file()}
    policy=fit();stable(ROOT/'record_policy.json',policy)
    freeze=stable(ROOT/'x2_predlock.json',dict(compiler=sha(__file__),collector=sha(ROOT/'collect_write.py'),software=program,
             mode=sha(ROOT/'record_mode.py'),manifest=sha(ROOT/'x2_manifest.json'),freeze=sha(ROOT/'write_freeze.json'),
             chosen=sha(ROOT/'record_policy.json')))
    print('Frozen new threshold',policy['cutoff'])
    data=get(ROOT/'x2_input.json');cache=ROOT/'x2_cache';cache.mkdir(exist_ok=True)
    records=[];net=MiniCPM();started=time.perf_counter()
    for i,item in enumerate(data,1):
        uid=item['id'];q=item['q'];path=cache/(uid+'.json')
        if not path.exists():
            logs=[];base=exercise(Memory,uid,q,logs,model=net)
            static=exercise(GuardedMemory,uid,q,logs,CONTROL)
            guard=exercise(GuardedMemory,uid,q,logs)
            rec=dict(id=uid,freeze=freeze,base=base,guard=guard,static=static,reads=logs,bare=net(item['bare']))
            for mode in ('verify','isolate'):rec[mode]=record_replay(item,rec,mode)
            stable(path,rec)
            time.sleep(.02)
        saved=get(path);assert saved['id']==uid and saved['freeze']==freeze
        records.append(saved)
        if i%48==0:print(i,'/',len(data),'elapsed',round(time.perf_counter()-started,2),flush=True)
    digest=emit(ROOT/'x2_predictions.json.gz',records)
    stable(ROOT/'x2_sealed.json',dict(count=len(records),predictions=digest,lock=freeze));print('Sealed.',len(records),digest)
if __name__=='__main__':collect()
