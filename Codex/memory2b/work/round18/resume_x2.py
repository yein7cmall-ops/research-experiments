"""Normalize one backspace in B161, keep the other original requests and stored predictions."""
import json,time
from cycle2 import exercise,record_replay,Memory,GuardedMemory,MiniCPM,CONTROL,ROOT,sha,get,stable,emit,verify_program,fit
def clean_input(item):
    return json.loads(json.dumps(item,ensure_ascii=False).replace('\\b','')) if item['id']=='B161' else item
def run():
    verify_program()
    orig=get(ROOT/'x2_predlock.json');freeze=sha(ROOT/'x2_predlock.json')
    assert orig['compiler']==sha(ROOT/'cycle2.py') and orig['mode']==sha(ROOT/'record_mode.py')
    assert get(ROOT/'record_policy.json')==fit()
    for k,v in orig['software'].items():assert sha(ROOT/'memory2b'/k)==v
    rows=get(ROOT/'x2_input.json')
    cleaned=[clean_input(x) for x in rows]
    assert [x['id'] for x,z in zip(rows,cleaned) if x!=z]==['B161'] and rows[160]['bare']['sentences'][0].count('\x08')==1
    amend=stable(ROOT/'x2_amend.json',dict(original=freeze,correction='Remove one U+0008 in the premise for B161 from both model views. No other change. Original saved inputs remain available.',code=sha(__file__),review=sha(ROOT/'review_commit.json')))
    cache=ROOT/'x2_cache';records=[];net=MiniCPM()
    for i,item in enumerate(cleaned,1):
        uid=item['id'];path=cache/(uid+'.json')
        if not path.exists():
            q=item['q'];logs=[];base=exercise(Memory,uid,q,logs,model=net)
            static=exercise(GuardedMemory,uid,q,logs,CONTROL);guard=exercise(GuardedMemory,uid,q,logs)
            rec=dict(id=uid,freeze=freeze,amend=amend,base=base,guard=guard,static=static,reads=logs,bare=net(item['bare']))
            for mode in ('verify','isolate'):rec[mode]=record_replay(item,rec,mode)
            stable(path,rec);time.sleep(.015)
        saved=get(path);assert saved['id']==uid and saved['freeze']==freeze
        if i>=161:assert saved['amend']==amend
        records.append(saved)
    digest=emit(ROOT/'x2_predictions.json.gz',records)
    stable(ROOT/'x2_sealed.json',dict(count=len(records),predictions=digest,lock=freeze,amend=amend));print('Sealed.',len(records),digest)
if __name__=='__main__':run()
