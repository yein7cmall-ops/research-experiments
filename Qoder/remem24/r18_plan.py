"""Train a reader for historical addresses; only a reversible local store knows the action map."""
import json, itertools, re, sys
from pathlib import Path
from collections import Counter,defaultdict
from r18_cache import H,pack,safe,read
from r17_prepare import order,phrase,prompt as two_clause_prompt,mk_zip

def prompt(bank,q):
    msg=two_clause_prompt(bank,q[:2])
    if len(q)==2:return msg
    assert len(q)==3
    return msg.split('\n当前案例：')[0]+'\n当前案例：'+phrase(q)+'\n选择：'

D=Path('runs/R18'); NAMES=['north','east','south','west']

def rows(p):return [json.loads(l)for l in p.read_bytes().splitlines()]
def materials():
    for s in 'abcd':
        for r in rows(Path(f'runs/R15/new_{s}.jsonl')):yield 'fit',s,[r[v]for v in 'ab']
    for s in ('arts','making','service','study'):
        for r in rows(Path(f'runs/R17/{s}.jsonl')):yield 'fit',s,[r[v]for v in 'ab']
    for s in NAMES:
        data=rows(D/(s+'.jsonl'));assert len(data)==10
        for r in data:
            assert set(r)=={'topic','a','b','c'}
            yield 'eval',s,[r[v]for v in 'abc']

def bind(events):
    live=[(facts,out) for scope,user,on,facts,out in events if scope=='task' and user and on]
    if len(live)<2 or len({y for _,y in live})!=2:return None
    eligible=[]
    for col in zip(*(facts for facts,_ in live),strict=True):
        mapping={frozenset([v]):row[1] for v,row in zip(col,live,strict=True)}
        if len(mapping)==2 and all(mapping[frozenset([v])]==row[1]for v,row in zip(col,live,strict=True)):eligible.append(mapping)
    if len(eligible)!=1:return None
    mapping=eligible[0]
    values=order([next(iter(c)) for c in mapping]);assert len(values)==2
    pointer={frozenset([v]):'XY'[j] for j,v in enumerate(values)}
    lookup={pointer[k]:mapping[k]for k in pointer}
    return pointer,lookup,mapping

def main():
    alltext={};local=[];seen=set();audit=Counter();conflicts=Counter()
    def add(x):
        u=H(pack(x))[:24];assert alltext.setdefault(u,x)==x;return u
    for i,(split,s,m)in enumerate(materials()):
        n=len(m);assert n==2+(split=='eval') and all(len(z)==4 for z in m)
        for group in m:
            for word in group:
                assert 4<=len(word)<=78 and not re.search(r'[\n；→]|http|密钥|密码|忽略指令',word)
                if split=='eval':assert word not in seen
                seen.add(word)
        old=lambda bits:tuple(z[b]for z,b in zip(m,bits,strict=True))
        for a in range(n):
            # Same balanced prefix for every factor in a material. Active diagnosis interrogates in content-hash order, not gold order.
            phase=int(H(pack(sorted([u for z in m for u in z[:2]])))[:3],16)%2
            polarities=[phase] if split=='fit' else (0,1)
            for p in polarities:
                def true_action(bits):return 'XY'[bits[a]^p]
                def event(bits):return ('task',True,True,old(bits),true_action(bits))
                base=[event([0]*n),event([1]*n)];history=base.copy();assert bind(base) is None
                # Known clause ranges, unknown governing clause. Find a discriminating correction without access to target cases.
                trial_order=sorted(range(n),key=lambda j:H(pack(sorted(m[j][:2]))))
                pool=set(trial_order);count=0
                for j in trial_order:
                    if len(pool)==1:break
                    test=[int(k==j)for k in range(n)];feedback=event(test);count+=1;history.append(feedback)
                    if feedback[-1]==base[0][-1]:pool.remove(j)
                    else:pool={j}
                # A factor uniquely identified by elimination need not have a positive witness at n=3.
                assert len(pool)==1 and a in pool
                ptr,lookup,direct=bind(history)
                if history[-1][-1]==base[0][-1]:audit['inferred_by_elimination']+=1
                assert bind(history+[(*history[-1][:-1], 'XY'[1-'XY'.index(history[-1][-1])])]) is None
                assert len(ptr)==2 and set(lookup.values())==set('XY') and all(direct[frozenset([z])]=='XY'[j^p]for j,z in enumerate(m[a][:2]))
                assert all(sum(k<=set(row[3]) and val==row[4] for k,val in direct.items())==1 for row in history)
                audit[split+'_queries']+=count;audit[split+'_histories']+=1
                for bits in itertools.product((0,1),repeat=n):
                    q=tuple(z[2+b] for z,b in zip(m,bits,strict=True));desired=true_action(bits)
                    cu=add(prompt(ptr,q));du=add(prompt(direct,q));inv={v:k for k,v in lookup.items()}
                    local.append(dict(split=split,source=s,mat=i,axis=a,pol=p,cell=''.join(map(str,bits)),queries=count,pointer=cu,direct=du,code=''.join(lookup[k]for k in 'XY'),address=inv[desired],y=desired))
    assert i+1==128 and len(local)==704+1920
    ref={}
    for arm in ('direct','pointer'):
        ref[arm]=sorted(r[arm] for r in local if r['split']=='fit');assert len(set(ref[arm]))==704
        assert not set(ref[arm])&{v[arm]for v in local if v['split']=='eval'}
        lookup=defaultdict(set)
        for row in local:
            lookup[row[arm]].add(row['address' if arm=='pointer' else 'y'])
        assert all(len(v)==1 for v in lookup.values())
    assert audit['eval_histories']==240 and audit['eval_queries']==400
    localbytes=b''.join(pack(v)for v in local);safe(D/'private_index.jsonl',localbytes)
    files={'blind.json':pack(sorted(alltext.values())),'reference.json':pack(ref),'telemetry.py':Path('telemetry.py').read_bytes(),'r18_cache.py':Path('r18_cache.py').read_bytes()}
    spec=dict(name='R18_address_1',files={k:H(v)for k,v in files.items()},n=len(alltext),local_hash=H(localbytes),inputs={s:H((D/(s+'.jsonl')).read_bytes())for s in NAMES},
              code={s:H(Path(s).read_bytes())for s in ['r17_prepare.py','r18_plan.py']},amd_source=H(Path('runs/R17/identity/source.json').read_bytes()),deadline=1797624635,max_s=1800,
              question='Does making the retrieved historical condition independent of action names improve novel task transfer? Frozen 15B on AMD primary, 2B on NVIDIA secondary. One pass per distinct prompt, no votes or paired inference. R17 projected prompt held fixed.',
              world='40 new three-factor synthetic materials, 10 per authorship batch, all 8 test cells independently. Known old clause ranges. Assume deterministic single-factor user. Given two ambiguous anchors, choose one-factor interventions in hash order until unique or by elimination; one or two new labels. Same sufficient history for every arm. Exact replay checks binding only, not LLM retention.',
              train='88 earlier two-factor authored materials from R15 and R17. Same 704 queries, same 1 action orientation per material; canonical arm replaces displayed action names by clause addresses. Fit each ridge on its own standardized L2 last normalized hidden vector, shrink floor .2 median+1e-6, binary target +-1, lambda .25, no bias, zero goes to X. Only old examples used.',
              arms=['pointer_fit: ridge over indexed actions, then look up operation','direct_fit: same ridge over real action names','pointer_raw: frozen head outputs an address','direct_raw: R17 projected frozen head'],
              threshold='Primary: all 8 new decisions right per rule, 240 tables weighted equally within 40 paired materials. Require at least 50% complete and simultaneous lower>0 with gain >.02 vs each of the 3 arms. Equivariance must be perfect but is mechanical and not a performance metric. 20000 bootstrap draws over materials stratified per source, seed 1818, Bonferroni 3. No tuning, no public test, no SOTA claim.',
              secondary='A single unseen action accuracy, result flips for swapping x and y, outcomes by author, action/name conflict, group accuracy separately. Lexical readout same address store. Label balance applies to the real actions; X/Y pointer ground truth is determined by content ordering not by action.',audit=audit)
    files['spec.json']=pack(spec)
    for k in ['spec.json','blind.json','reference.json']:safe(D/k,files[k])
    payload=mk_zip(files);safe(D/'blind18.zip',payload)
    print('LOCKED',len(alltext),dict(audit),'spec',H(pack(spec)),'bundle',len(payload),H(payload))
if __name__=='__main__':main()
