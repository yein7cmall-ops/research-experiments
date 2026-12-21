"""Run the shipped local 2B connector, then score matched policy variants on real logits."""
from pathlib import Path
import json,sys,hashlib,time,datetime,os
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base/'product'))
from memory2b.local import MiniCPM
from memory2b.gate import normalize,decide
from sample import get,lock,sha_file,work
def run():
    net=MiniCPM();start=time.monotonic()
    refs=get(base/'memory_inputs.json')
    batches=[]
    for name,source in [('archive120',refs),('development360',get(base/'training.json'))]:
        activities=[dict(id=r['id'],q=normalize(r)) for r in source]
        batches.append((name,activities))
    data={'code':{k:sha_file(base/'product'/'memory2b'/k) for k in ['local.py','risk.py','gate.py','selector.py','check_cancel.py','risk.json','contrast_1214.npz']},'at':'same 2B model, all inputs run once in deterministic batches of 12. Score raw / previous / protected on identical input. Retain results even if gate data unfavorable.'}
    data['ids']=hashlib.sha256(json.dumps(batches,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    lock(base/'live_plan.json',data)
    records={}
    for name,inputs in batches:
        out=[]
        for i in range(0,len(inputs),48):
            if (base/'STOP').exists():raise InterruptedError
            chunk=inputs[i:i+48];scores=net.predict_many([r['q'] for r in chunk],batch_size=12)
            for r,s in zip(chunk,scores,strict=True):
                pre=decide(r['q'],s,policy='prior');pred=decide(r['q'],s,policy='protected')
                out.append({'id':r['id'],'read':s,'prior':pre,'protected':pred})
            print('Live socket-free inference',name,len(out),flush=True);time.sleep(.15)
        records[name]=out
    print('Complete',net.dev,round(time.monotonic()-start,2));lock(base/'live_predictions.json',dict(plan=sha_file(base/'live_plan.json'),results=records))
if __name__=='__main__':run()
