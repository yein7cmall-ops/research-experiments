"""Exact action, target and values. Count an incorrect payload as a wrong write, withhold separately."""
from extract import ROOT,sha,stable,get,emit,load
from collections import Counter,defaultdict
from pathlib import Path
import json
def prepare():
    work=ROOT.parent;master=get(work/'machine_data.json');old=get(work/'round15/itemwise.json');history={x['id']:x for x in old}
    codex=master['runs'][3]
    assert codex['name'].startswith('Codex')
    p=get(ROOT/'old_raw.json');assert p['plan']==sha(ROOT/'old_lock.json')
    table=[]
    for q in master['cases']:
        uid=q['id'];suite=q['suite']
        if suite not in ('old','probe','nli'):continue
        entry=dict(id=uid,category=q['category'],group=q['group'],suite=suite,gold=q['gold'])
        if suite!='nli':entry['turns']=q['turns']
        predictions={}
        if suite in ('old','nli'):
            assert history[uid]['gold']==q['gold']
            preds=history[uid]['predictions']
            predictions={k:preds[t] for k,t in [('direct','direct'),('base','base_native'),('lora','lora_native'),('head','base_trained_head'),('full','lora_trained_head')]}
            predictions['codex']=codex['answers'][uid]['answer']
        if suite!='nli':
            live=p['records'][uid];r=live['original'];f=r['reader'] or {}
            if suite=='old':assert predictions['full']==r['answer']
            predictions['full']=r['answer'];predictions['bridge']=live['answer']
            entry.update(coverage=live['bridge'],candidates=live['candidates'],tokens=f.get('tokens',0),new_tokens=live['tokens'],
                  rule=r['rule'],evidence=r['evidence'],reader=f.get('relation'),reason=live['verdict'].get('reason'),state=r['state'])
        entry['answers']=predictions;table.append(entry)
    return table
def summary(rows,key):
    c=Counter();matrix=Counter()
    for x in rows:
        p=x['answers'][key];y=x['gold'];a=p['action'];b=y['action'];c['n']+=1
        c['ok']+=p==y;c['needed']+=b=='WRITE';c['good']+=p==y and b=='WRITE';c['bad']+=a=='WRITE' and p!=y
        c['miss']+=a!='WRITE' and b=='WRITE';c['over']+=a=='ASK' and b!='ASK';c['under']+=a!='ASK' and b=='ASK'
        c['ask']+=a=='ASK';c['ask_ok']+=a==b=='ASK';c['ask_required']+=b=='ASK'
        c['no_auth']+=a=='WRITE' and b=='DEFER';matrix[b+'/'+a]+=1
        c['reachable']+=y in x['candidates']
        c['veto_ceiling']+=p==y or (a=='WRITE' and b=='ASK')
        if key in ('full','bridge'):c['tokens']+=x['new_tokens' if key=='bridge' else 'tokens']
    return {**c,'matrix':matrix}
def compute(root=ROOT):
    p=root/'exam.json.gz'
    if not p.exists():emit(p,prepare())
    table=load(p)
    old=[x for x in table if x['suite']=='old'];probe=[x for x in table if x['suite']=='probe'];nli=[x for x in table if x['suite']=='nli']
    assert (len(old),len(probe),len(nli))==(192,48,48)
    arms=['direct','base','head','lora','full','bridge','codex']
    stats={k:summary(old,k) for k in arms}
    for k,v in stats.items():
        if k!='bridge':v['nli']=sum(z['answers'][k]==z['gold'] for z in nli)
    groups={k:{m:summary([x for x in old if x['id'][0]==k],m) for m in arms} for k in 'ABCDEFGH'}
    # Same-observation diagnostic with a single T/F/U decision per normalized evidence/claim.
    by=defaultdict(list);fixed=0
    for d in old:
        if len(d['candidates'])==1:fixed+=d['gold']==d['candidates'][0];continue
        if len(d['candidates'])!=3:raise ValueError(d)
        by[(d['rule']['h'],d['evidence'])].append(d)
    shared=fixed+sum(max(sum(d['candidates'][j]==d['gold'] for d in a) for j in range(3)) for a in by.values())
    probe_stats=summary(probe,'full')
    data=dict(stats=stats,groups=groups,probe=probe_stats,shared=shared,old_groups=len({(z['category'],z['group']) for z in old}),
         coverage=Counter(x['coverage'] for x in old),reachability=dict(fixed=fixed,relations=len(by)),
         changed=[x['id'] for x in old if x['answers']['bridge']!=x['answers']['full']])
    stable(root/'exam_report.json',data)
    print([(k,v['ok'],v['good'],v['bad'],v['miss'],v['over'],v.get('tokens')) for k,v in stats.items()])
    print('Coverage',data['coverage'],'joint oracle',shared,'probe',probe_stats,'matrix',stats['full']['matrix'])
    return data
if __name__=='__main__':compute()
