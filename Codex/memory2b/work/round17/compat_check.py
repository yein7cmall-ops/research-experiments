from sample import *
import sys,json,gzip,cProfile,profile,collections
sys.path.insert(0,str(here/'product'))
from memory2b.existing import prepare_schedule,propose_schedule
from memory2b import Memory,from_readout
sys.path.insert(0,str(old/'third'))
import value
def series(f):
    with gzip.open(f,'rt',encoding='utf8') as stream:return [json.loads(line) for line in stream]
def run():
    src=old/'third/data/natural';inputs=series(src/'input.jsonl.gz')
    assert sha_file(src/'gold.jsonl.gz')==get(src/'plan.json')['config']['truth']
    gold=series(src/'gold.jsonl.gz');saved=get(here/'compat_results.json')['records']
    results=[]
    for x,r,y in zip(inputs,saved,gold,strict=True):
        assert x['id']==r['id']==y['id']
        row=prepare_schedule(x['lines'],x['aliases'],value.parse)
        assert row['condition']==r['query'] and row['write_when']==r['trigger']
        requests=collections.deque(r['reads'])
        def cached(q):
            request=requests.popleft();assert q==request['q'];return request['response']
        with Memory(':memory:',cached) as memory:
            s='test';memory.set_permission(s,True)
            a=propose_schedule(memory,s,x['lines'],x['aliases'],value.parse,auto_commit=True)
            assert not requests
            flag=memory.get(s,row['key'])
            got=dict(action='WRITE' if flag else a['action'],target=row['key'] if flag else None,values=flag['value'] if flag else {})
            assert got==r['final']
            results.append(dict(group=y['group'],target=row['key'],messages=x['lines'],expected=y['wanted'],current=got,baseline=r['old'],id=x['id'],tokens=r['tokens'],base_tokens=r['previous_tokens'],readCount=len(r['reads'])))
    lock(here/'compat_verified.json',results)
    print('Existing dialogue parser + memory store, reference replay passed',len(results))
if __name__=='__main__':run()
