"""Offline verification of published measurements using the shipped gate and real saved logits.
No GPU, model download, network service or user memory store needed.
"""
from pathlib import Path
import sys,json,hashlib,collections,math,random
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from memory2b import Memory,assess,decide,normalize
from memory2b.check_cancel import review
from memory2b.local import prompt
from memory2b.risk import softmax
from memory2b.scope import independent
def read(k):return json.loads((root/k).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def key(q):return hashlib.sha256(json.dumps([prompt(q)],ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()).hexdigest()
def raw(z,side='T'):
    p,tag,gap=softmax(z['scores'])
    return 'ASK' if tag=='U' or (tag==side and gap<.1) else ('WRITE' if tag==side else 'CANCEL')
def replay(q,reads,side='T',value='valid'):
    from collections import deque
    q=normalize(q);events=deque(reads)
    def lookup(item):
        rec=events.popleft();assert item==rec['q'];return rec['response']
    with Memory(':memory:',lookup) as db:
        db.set_permission('audit',True);db.remember('audit','control',True)
        r=db.propose('audit','target',value,q,auto_commit=True,write_when=side)
        assert not events
        after=db.get('audit','target')
        assert bool(after)==(r['detail']['action']=='WRITE')
        if after:
            assert after['value']==value;assert db.withdraw('audit','target',after['version']) is None
        assert db.get('audit','control')['value'] is True
        return r['detail']
def verify_scores():
    manifest=read('hashes.json')
    for k,s in manifest.items():
        p=(root/k).resolve();assert root in p.parents and sha(p)==s,k
    data=read('audited.json');stats=read('final_stats.json')
    assert {k:len(rows) for k,rows in data.items()}==dict(release=144,dialogue=96,structured=2304,interactive=120,archive=120,development=360,transfer=864)
    report=read('release_predictions.json')['records'];questions=read('release_input.json');truth=read('release_truth.json')
    p=read('release_manifest.json')
    for k,t in [('input','release_input.json'),('truth','release_truth.json'),('source','final_topics.txt')]:assert p[k]==sha(root/t)
    for r,z,q,k in zip(data['release'],report,questions,truth,strict=True):
        assert r['id']==k['display'] and z['id']==q['id']==k['id'] and q['q']==r['q']
        assert r['gold']=={'T':'WRITE','F':'CANCEL','U':'ASK'}[k['truth']]
        assert r['old']==review(r['q'],raw(z['baseline_read']))['action']
        v=replay(r['q'],z['reads'])
        assert v['action']==r['after'] and v['tokens']==r['new_tokens'] and z['baseline_read']['tokens']==r['old_tokens']
        assert z['written']==(v['action']=='WRITE') and len(z['reads'])==r['n']
    d=read('compat_results.json')['records'];known=read('compat_verified.json');safe=read('old_safe.json')
    for z,q,old,r in zip(d,known,safe,data['dialogue'],strict=True):
        assert z['id']==q['id']==old['id'] and q['messages']==r['messages'] and r['gold']==q['expected']['action']
        assert z['old']['action']==raw(z['first']['response'],r['trigger'])==r['old']
        if z['final']['action']=='WRITE' and r['gold']=='WRITE':assert z['final']==q['expected']
        if z['old']['action']=='WRITE' and r['gold']=='WRITE':assert z['old']==q['expected']
        v=replay(z['query'],z['reads'],z['trigger'],z['final']['values'] or {'value':'preview'})
        assert r['after']==v['action'] and r['new_tokens']==v['tokens'] and r['old_tokens']==z['first']['response']['tokens']
    cache=read('scope_logits.json')['results'];legacy=read('legacy_results.json');cache.update(legacy['extra'])
    inp=read('structured_inputs.json');labels=read('structured_truth.json')
    for r,orig,label in zip(data['structured'],inp,labels,strict=True):
        assert label['id']==r['uid']==orig['id'] and label['wanted'][0]==r['gold']
        trigger='T' if orig['rule'][0]=='WRITE' else 'F'
        assert trigger==r['trigger']
        assert orig['e']==('' if '；' in orig['e'] else ' ').join(r['q']['sentences'])
        assert orig['h']==r['q']['claim']
        assert label['wanted'][1]==([orig['target']] if r['gold']=='WRITE' else [])
        assert r['old']==raw(cache[r['previous_key']],r['trigger']) and cache[r['previous_key']]['tokens']==r['old_tokens']
        assert r['full']==raw(cache[r['first_key']],r['trigger'])
        assert r['previous_key']==legacy['data'][orig['id']]['key']
        keys=[]
        def lookup(v):
            code=key(v);keys.append(code);return cache[code]
        with Memory(':memory:',lookup) as mem:
            s='check';mem.set_permission(s,True);q=r['q'];sources=[]
            for i,st in enumerate(q['sentences']):
                mem.remember(s,'a'+str(i),st);sources.append('a'+str(i))
            mem.remember(s,'control',3)
            res=mem.from_memory(s,orig['target'],'ok',sources=sources,aliases=q['aliases'],claim=q['claim'],target=q['target'],other=q['other'],lang=q['lang'],separate_records=True,write_when=trigger,auto_commit=True)
            assert keys==r['reads'] and res['detail']['action']==r['after']
            assert sum(cache[k]['tokens'] for k in keys)==r['new_tokens']
            stored=mem.get(s,orig['target']);assert bool(stored)==(r['after']=='WRITE')
            if stored:
                for kk in sources:mem.withdraw(s,kk,mem.get(s,kk)['version'])
                assert mem.get(s,orig['target']) is None and mem.get(s,'control')['value']==3
    for name in ['interactive','archive','development','transfer']:
        for r in data[name]:
            z=replay(r['q'],r['reads'])
            assert z['action']==r['after'] and z['tokens']==r['new_tokens']
            assert decide(r['q'],r['reads'][0]['response'],policy='prior')['action']==r['old']
    for name,items in data.items():
        for action,token,metric in [('old','old_tokens','before'),('after','new_tokens','after')]:
            v=stats[name][metric]
            out=dict(n=len(items),ok=sum(r[action]==r['gold'] for r in items),good=sum(r[action]==r['gold']=='WRITE' for r in items),
                     bad=sum(r[action]=='WRITE' and r['gold']!='WRITE' for r in items),miss=sum(r[action]!='WRITE' and r['gold']=='WRITE' for r in items),
                     ask=sum(r[action]=='ASK' for r in items),correctAsk=sum(r[action]==r['gold']=='ASK' for r in items),
                     over=sum(r[action]=='ASK' and r['gold']!='ASK' for r in items),needed=sum(r['gold']=='ASK' for r in items),tokens=sum(r[token] for r in items))
            assert v==out,(name,v,out)
        print(name,stats[name]['before']['bad'],'->',stats[name]['after']['bad'],'false writes,',len(items),'rows')
    print('PASS. Verified recorded actions, paired counts, model input totals and SQLite effects. Multi-run replays are not independent trials.')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Do not run verification with -O')
    verify_scores()
