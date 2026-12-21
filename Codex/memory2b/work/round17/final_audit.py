from sample import *
import sys, tempfile, collections, json,gzip
sys.path.insert(0,str(here/'product'))
from memory2b import Memory,assess,decide,normalize
from memory2b.local import prompt
from memory2b.scope import independent
from memory2b.risk import softmax
from memory2b.check_cancel import review as earlier
from run_scope import make,raw_act,load
def key(q):return h(prompt(q))
def clean(record):
    return {k:record.get(k) for k in ('action','tokens','reason','gap','second_gap','second_tag','calls','model_action')}
def get_source(k):return get(here/k)
def recheck(q,y,steps):
    stack=collections.deque(steps)
    def answer(item):
        pair=stack.popleft();assert item==pair['q'],(item,pair);return pair['response']
    with Memory(':memory:',reader=answer) as store:
        store.set_permission('trial',True)
        out=store.propose('trial','proposed',True,q,auto_commit=True,write_when=y)
        assert not stack and (store.get('trial','proposed') is not None)==(out['action']=='COMMITTED')
        return out['detail']
def main():
    result={}
    public=[];priors=[];control=[]
    for row,z,ref in zip(get_source('release_input.json'),get_source('release_predictions.json')['records'],get_source('release_truth.json'),strict=True):
        assert row['id']==z['id']==ref['id'];q=row['q'];d=recheck(q,'T',z['reads'])
        assert clean(d)==clean(z['decision'])
        zz=z['baseline_read'];pp,tag,gap=softmax(zz['scores'])
        raw='CANCEL' if tag=='F' else ('WRITE' if tag=='T' and gap>=.10 else 'ASK')
        pre=earlier(q,raw)['action'];assert pre==z['old']['action']
        public.append(dict(id=ref['display'],group=ref['group'],kind=ref['kind'],q=q,gold={'T':'WRITE','F':'CANCEL','U':'ASK'}[ref['truth']],
                 old=pre,after=d['action'],raw=raw,old_tokens=zz['tokens'],new_tokens=d['tokens'],n=len(z['reads']),reason=d['reason'],score=zz['scores'],detail=clean(d),
                 secondary=z['reads'][1]['response']['scores'] if len(z['reads'])>1 else None))
    result['release']=public
    # Reproduce the earlier application's adapter interface, including turn parser outputs and all fields.
    comp=get_source('compat_results.json')['records'];verified=get_source('compat_verified.json')
    for x,r in zip(comp,verified,strict=True):
        assert x['id']==r['id'];d=recheck(x['query'],x['trigger'],x['reads'])
        assert d['action']==r['current']['action']
        for check in ('current','baseline'):
            if r[check]['action']=='WRITE' and r['expected']['action']=='WRITE':
                assert r[check]==r['expected']
        priors.append(dict(id='D%03d'%(len(priors)+1),group=r['group'],kind='dialogue',q=x['query'],messages=r['messages'],desired=r['expected'],trigger=x['trigger'],
                  gold=r['expected']['action'],old=r['baseline']['action'],after=d['action'],old_tokens=r['base_tokens'],new_tokens=r['tokens'],n=r['readCount'],reason=d['reason']))
    result['dialogue']=priors
    print('Live proof validated',len(priors),len(public))
    cached=get_source('scope_logits.json')['results'];leg=get_source('legacy_results.json');cached.update(leg['extra'])
    src=old/'third/data/split';inputs=load(src/'input.jsonl.gz');refs=load(src/'gold.jsonl.gz')
    prior=get_source('scope_predictions.json')['records'];first=get_source('final_scope.json')
    test_evidence=[];previous_missing=0
    for j,(x,truth,p,firstrow) in enumerate(zip(inputs,refs,prior,first,strict=True)):
        uid=x['id'];assert uid==truth['id']==p['id']==firstrow['id']
        q,rq=make(x);a=leg['data'][uid]
        old_score=cached[a['key']]
        assert a['action']==raw_act(old_score,p['trigger']);full=cached[key(rq)]
        assert p['full'][0]==raw_act(full,p['trigger'])
        seen=[]
        def read(v):
            idx=key(v);seen.append(idx);return cached[idx]
        with Memory(':memory:',reader=read) as m:
            m.set_permission('local',True)
            for i,st in enumerate(q['sentences']):m.remember('local','s'+str(i),st)
            m.remember('local','keep',0);y=m.from_memory('local','answer','accepted',sources=['s0','s1'],target=q['target'],other=q['other'],claim=q['claim'],aliases=q['aliases'],lang=q['lang'],separate_records=True,auto_commit=True,write_when=p['trigger'])
            det=y['detail'];stored=m.get('local','answer')
            assert bool(stored)==(det['action']=='WRITE')
            assert det['tokens']==sum(cached[k]['tokens'] for k in seen)
            if stored:
                for k in ['s0','s1']:m.withdraw('local',k,m.get('local',k)['version'])
                assert m.get('local','answer') is None and m.get('local','keep')['value']==0
            assert truth['wanted'][1]==([x['target']] if truth['wanted'][0]=='WRITE' else [])
            control.append(dict(id='S%04d'%(j+1),uid=uid,group=truth['group'],kind='records',q=q,gold=truth['wanted'][0],old=a['action'],old_tokens=a['tokens'],after=det['action'],new_tokens=det['tokens'],n=len(seen),reason=det['reason'],full=p['full'][0],full_tokens=p['full'][1],old_policy=firstrow['final'][0],old_policy_tokens=firstrow['final'][1],trigger=p['trigger'],first_key=key(rq),previous_key=a['key'],reads=seen))
    result['structured']=control
    print('Structured',len(control),'missing',sum(r['reason']=='missing_documentation' for r in control))
    other_rows=[]
    from recheck import get_sets
    extras=get_source('recheck_new.json')['extra'];index=get_source('gold.json');byid={r['id']:r for r in get_source('training.json')}
    xlabels={x['id']:x for x in get_source('new_labels.json')};classic=get_source('final_classic.json')
    for tag,rows in get_sets():
        data=[]
        for i,(uid,q,logit) in enumerate(rows):
            calls=[]
            def read(v):
                k=key(v);response=logit if k==key(q) else extras[k];calls.append(dict(q=v,response=response));return response
            d=assess(q,read);before=decide(q,logit,policy='prior');prev=classic[tag][i]
            assert uid==prev['id'] and d['action']==prev['after']['action'] and d['tokens']==prev['after']['tokens']
            if tag in ('archive','interactive'):ref=index[uid];goal={'T':'WRITE','F':'CANCEL','U':'ASK'}[ref['gold']];label=ref['original']
            elif tag=='development':ref=byid[uid];goal=ref['label'];label=uid
            else:ref=xlabels[uid];goal={'T':'WRITE','F':'CANCEL','U':'ASK'}[ref['label']];label='X%03d'%(i+1)
            data.append(dict(id=label,group=ref['group'],kind=ref.get('kind','archive'),q=q,gold=goal,old=before['action'],old_tokens=before['tokens'],after=d['action'],new_tokens=d['tokens'],n=len(calls),reason=d['reason'],reads=calls))
        result[tag]=data
    (here/'audited.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    for tag,rows in result.items():
        def summary(k,cost):
            return [sum(x[k]==x['gold'] for x in rows),sum(x[k]==x['gold']=='WRITE' for x in rows),sum(x[k]=='WRITE' and x['gold']!='WRITE' for x in rows),sum(x[k]!='WRITE' and x['gold']=='WRITE' for x in rows),sum(x[k]=='ASK' for x in rows),sum(x[cost] for x in rows)]
        print(tag,len(rows),summary('old','old_tokens'),summary('after','new_tokens'))
if __name__=='__main__':main()
