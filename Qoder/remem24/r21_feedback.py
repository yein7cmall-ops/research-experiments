"""Recover a reusable condition from three action outcomes without seeing the aligned columns.
Actions are synthetic, always local. Source clauses are supplied, their correspondence is not.
"""
import json,itertools,math,re
from collections import Counter,defaultdict
from pathlib import Path
from r20_scope import J,H,read,put,key
from r17_prepare import mk_zip
D=Path('runs/R21');P=Path('runs/R18');names=('north','east','south','west')

def rows(p):return list(map(json.loads,p.read_bytes().splitlines()))
def arrange(strings):return sorted(strings,key=key)

def signatures(scenes):
    # incidence code of a value across observations; no access to an axis name or table coordinate
    return {word:tuple(int(word in event)for event in scenes) for word in set().union(*scenes)}

def design(pool):
    # Survey unlabeled available situations, not future reworded evaluation prompts. Pick three that disambiguate all six literal rules.
    for subset in itertools.combinations(arrange(pool),3):
        sig=signatures(subset)
        if len(sig)==6 and len(set(sig.values()))==6 and all(0<sum(z)<3 for z in sig.values()):return list(subset)
    raise ValueError('No complete contrast design')

def reconstruct(events):
    live=[(event,action)for scope,is_user,valid,event,action in events if scope=='task' and is_user and valid]
    if len(live)<3 or len(set(a for _,a in live))!=2:return None
    sig=signatures([event for event,_ in live]);out={}
    for code in 'XY':
        target=tuple(int(a==code) for _,a in live);candidates=[v for v,bits in sig.items() if bits==target]
        if len(candidates)!=1:return None
        out[candidates[0]]=code
    return out

def display(bank,q):
    records=[('；'.join(arrange(s)),a) for s,a in bank]
    return ('用户办理不同案例时有两种处理方式X和Y。选择始终取决于同一个条件，其他条件不影响操作。换一个领域也沿用相同规则。'
            '下面记录是用户已经确认的做法。根据记录处理当前案例。只输出X或Y。\n已确认的记录：\n'+'\n'.join('· '+s+' → '+a for s,a in sorted(records,key=lambda z:key(z[0])))+'\n当前案例：'+'；'.join(arrange(q))+'\n选择：')

def lexical(bank,q):
    def bow(s):return Counter([*s]+[s[k:k+2]for k in range(len(s)-1)])
    v=bow(''.join(arrange(q)))
    def fit(s):
        w=bow(s);return sum(w[k]*v[k]for k in w)/math.sqrt(sum(n*n for n in w.values())*sum(n*n for n in v.values()))
    a,b=arrange(bank);return bank[b if fit(b)>fit(a) else a]

def fields():
    for author in names:
        material=rows(P/(author+'.jsonl'));raw=rows(D/(author+'_questions.jsonl'));novel=rows(D/(author+'_reword.jsonl'))
        assert len(material)==len(raw)==len(novel)==10
        for m,facts,rewritten in zip(material,raw,novel,strict=True):
            assert facts==[s for k in 'abc'for s in m[k][2:]] and len(set(rewritten))==len(rewritten)==6
            assert all(6<=len(s)<=70 and not re.search(r'[；;→\n]|https?:|密码|密钥|忽略指令',s)and s not in facts for s in rewritten)
            yield author, m, facts, rewritten

def make():
    source={};queue={};index=[];audits=Counter();seen=set();plans=[]
    def add(bank,q):
        text=display(bank,q);u=key(text);assert queue.setdefault(u,text)==text;return u
    for i,(author,m,facts,new) in enumerate(fields()):
        assert not set(new)&seen;seen.update(new)
        true_cells=list(itertools.product((0,1),repeat=3))
        # Cell/axis labels are simulator-only. The writer and planner receive only shuffled statements and feedback.
        def cell(bits,words):return tuple(arrange([words[2*j+b]for j,b in enumerate(bits)]))
        pool={cell(bits,facts):bits for bits in true_cells}
        assert len(pool)==8
        selected=design(list(pool));support=[pool[t] for t in selected];targets=[b for b in true_cells if b not in support];assert len(targets)==5
        assert selected==design(list(pool)[::-1]);plans.append([key(t)for t in selected])
        for a in range(3):
            origin=m['abc'[a]][:2];retained=[]
            for polarity in (0,1):
                act=lambda bits:'XY'[bits[a]^polarity]
                events=[('task',True,True,s,act(pool[s])) for s in selected]
                state=reconstruct(events);assert state=={facts[2*a+j]:'XY'[j^polarity]for j in (0,1)}
                assert reconstruct(events[:2]) is None
                for flags in [('unrelated',True,True),('task',False,True),('task',True,False)]:
                    assert reconstruct(events[:2]+[(*flags,*events[-1][3:])]) is None
                    assert reconstruct(events+[(*flags,events[0][3],'XY'[1-'XY'.index(events[0][4])])])==state
                    audits['scope']+=2
                assert reconstruct(events+[( *events[0][:-1],'XY'[1-'XY'.index(events[0][4])])]) is None
                assert reconstruct(events[::-1])==state;audits['order_conflict']+=2
                support_bank=[r[3:]for r in events];old_bank=[([z],'XY'[t^polarity])for t,z in enumerate(origin)]
                learned=[([z],state[z]) for z in arrange(state)]
                for s,label in support_bank:
                    active=set(state)&set(s);assert len(active)==1 and state[next(iter(active))]==label
                    audits['observed_replayed']+=1
                # Unknown feedback on an old combination cannot be silently filled by a current model prediction.
                for bits in true_cells:
                    query=cell(bits,new);y=act(bits);v=''.join(map(str,bits));partition='seen_shape' if bits in support else 'new_shape'
                    # canonical addresses are independent of action bindings; the action map is applied only offline.
                    compiled=[(st,'XY'[j]) for j,(st,_) in enumerate(learned)];code=''.join(z[1]for z in learned)
                    baseline=[([z],'XY'[j])for j,z in enumerate(arrange(origin))];prior=''.join(dict((a[0],b)for a,b in old_bank)[z]for z in arrange(origin))
                    # Equally address-coded append arm: code the first displayed record as X. Decode only via its actual operation.
                    order=sorted(support_bank,key=lambda sv:key('；'.join(arrange(sv[0]))));first=order[0][1];link=first+'XY'[1-'XY'.index(first)]
                    append=[(s,'XY'[link.index(a)])for s,a in order]
                    row=dict(author=author,mat=i,axis=a,pol=polarity,cell=v,split=partition,y=y,prior=add(baseline,query),prior_link=prior,learned=add(compiled,query),learned_link=code,
                             append=add(append,query),append_link=link,lexical=lexical(state,query),feedback=''.join(a for s,a in support_bank))
                    index.append(row)
    assert len(index)==1920 and len(seen)==240
    for tag in ('prior','learned','append'):
        pairs=defaultdict(list)
        for r in index:pairs[r[tag]].append(r)
        assert len(pairs)==960 and all(len(pair)==2 and pair[0]['y']!=pair[1]['y'] and pair[1][tag+'_link']==pair[0][tag+'_link'][::-1] for pair in pairs.values())
    assert len(queue)==2880
    local=b''.join(J(r)for r in index);put(D/'labels_local.jsonl',local);blind=J(sorted(queue.values()));put(D/'blind.json',blind)
    for tag in names:
        for path in [D/(tag+'_reword.jsonl'),D/(tag+'_questions.jsonl'),P/(tag+'.jsonl')]:source[path.as_posix()]=H(path.read_bytes())
    files={'blind.json':blind,'r21_reader.py':Path('r21_reader.py').read_bytes(),'telemetry.py':Path('telemetry.py').read_bytes()}
    spec=J(dict(version='R21_feedback_1',files={k:H(v)for k,v in files.items()},source=source,source_sha=H(Path('runs/R17/identity/source.json').read_bytes()),n=len(queue),index=H(local),builder=H(Path(__file__).read_bytes()),audits=audits,plan=H(J(plans)),deadline=1797624635,
              question='Can three binary outcome labels without any rationale correct the memory itself? Rephrased independently after R20. No hidden user data or public test. Not a claim about external benchmarks.',
              hypothesis='One stable binary factor in a Cartesian 3x2 domain. Episodes provide pre-segmented but unordered descriptions. Each literal signature must be unique. Corrections or explicit confirmations needed; silence is not approval. Bind the unique matching pair, abstain on failed identification. No general guarantee under interactions.',
              chronology='Prior two old-domain clauses. Planner observes all eight unlabeled original descriptions, never new wording. It selects three old combinations by presence patterns. Three synthetic feedback actions provided including confirmations. Five not observed with labels are primary. All eight are now independently rephrased. Rewording authors saw only old target clauses, not user labels. The 40 topics are not new, and values repeat across scenes.',
              readout='All neural arms use same template, address coding, exact same frozen 15B and greedy one pass per distinct query. Prior uses old memory, append uses all three feedback records, learned uses two inferred predicates. Lexical uses identical inferred predicates but character uni/bigram cosine. Polarity reverse must flip but does not double statistical units.',
              primary='Complete 5 held-out rephrased combinations per rule. 120 unique rules across 40 paired materials; report accuracy also on rephrased anchors, corrected and damaged vs prior and append. 20000 stratified material bootstrap seed 2121, Bonferroni for 3 contrasts. Require >=.60 complete and >.02 gain with simultaneous lower >0 against prior, append and lexical, no loss in aggregate rephrased support accuracy vs append. Report directional changes separately. No public testing or reranking.'))
    put(D/'spec.json',spec);files['spec.json']=spec;blob=mk_zip(files);put(D/'blind21.zip',blob);print('locked',H(spec),len(blob),H(blob),len(queue),dict(audits))
if __name__=='__main__':make()
