"""Evaluate the shipping adapter path against the older local parser and its 96 field-aware examples."""
from sample import *
import json,sys,re,gzip,cProfile,profile,tempfile,time
sys.path.insert(0,str(here/'product'))
from memory2b import Memory,from_readout,normalize,decide
from memory2b.risk import name_match,normal,softmax
from memory2b.gate import resolve_names
sys.path.insert(0,str(old/'third'))
from runtime import Readout
import value
from lab import low_priority,single_lock,P
def table(p):
    with gzip.open(p,'rt',encoding='utf8') as f:return [json.loads(line) for line in f]
def run():
    low_priority()
    src=old/'third/data/natural';f=src/'input.jsonl.gz'
    assert sha_file(f)==get(src/'plan.json')['config']['inputs']
    rows=table(f);assert len(rows)==96
    plan=lock(here/'compat_plan.json',dict(input=sha_file(f),script=sha_file(Path(__file__)),parser=sha_file(old/'third/value.py'),model=sha_file(old/'third/runtime.py'),release=sha_file(here/'release_lock.json'),adapter=sha_file(here/'product/memory2b/contrast_1214.npz')))
    engine=Readout(arm='contrast_1214');assert engine.version==sha_file(here/'product/memory2b/contrast_1214.npz')
    direct=from_readout(engine)
    def lookup(q):
        z=direct(q)
        row=dict(q=q,response={k:z[k] for k in ['scores','tokens','method','weights']})
        records.append(row);return row['response']
    outputs=[]
    with single_lock(P/'gpu.lock'),tempfile.TemporaryDirectory(prefix='mem-compare-') as temp,Memory(Path(temp)/'store.db',reader=lookup) as store:
      for j,x in enumerate(rows):
        records=[];v,changed=value.parse(x['lines']);assert v['status']=='READ'
        rule=v['rule'];h0=rule['h'];trigger='T' if rule['yes']=='WRITE' else 'F';lang='zh' if re.search('[一-鿿]',h0) else 'en'
        groups=x['aliases']
        hits=[(i,n) for i,group in enumerate(groups) for n in group if name_match(normal(n)).match(normal(h0))]
        assert len(hits)==1,(x,hits)
        i,target=hits[0];other=groups[1-i][0 if lang=='zh' else 1]
        raw=dict(target=target,other=other,lang=lang,claim=h0,sentences=[v['e']])
        reader=lookup(raw);_,label,gap=softmax(reader['scores'])
        a='ASK' if label=='U' or (label==trigger and gap<.10) else ('WRITE' if label==trigger else 'CANCEL')
        def preview(action):
            return dict(action=action,target=v['target'] if action=='WRITE' else None,values=changed['fields'] if action=='WRITE' else {})
        baseline=preview(a)
        q=normalize(dict(target=target,other=other,claim=h0,lang=lang,evidence=v['e'],aliases=[groups[i],groups[1-i]]))
        uid=x['id'];store.set_permission(uid,True)
        store.remember(uid,'unrelated','untouched')
        out=store.propose(uid,v['target'],changed['fields'],q,write_when=trigger,auto_commit=True)
        got=store.get(uid,v['target']);action='WRITE' if got else out['action']
        assert (out['action']=='COMMITTED')==bool(got)
        if got:
            assert changed['fields']==got['value'];assert store.withdraw(uid,v['target'],got['version']) is None
        assert store.get(uid,'unrelated')['value']=='untouched'
        outputs.append(dict(id=uid,old=baseline,final=preview(action),query=q,reason=out['detail']['reason'],trigger=trigger,
                     first=records[0],reads=records[1:],tokens=out['detail']['tokens'],previous_tokens=reader['tokens']))
        if j%24==23:print('checked',j+1,flush=True)
        time.sleep(.03)
    print('done',lock(here/'compat_results.json',dict(plan=plan,records=outputs)))
if __name__=='__main__':run()
