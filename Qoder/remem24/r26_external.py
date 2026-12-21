"""Fresh-persona test of a narrow reference-binding mechanism. Public validation only; no API inference.
Freeze the evaluation and selector before acquiring independent user histories. Outputs never contain plaintext episodes.
"""
import csv,sys,io,time,collections,json,hashlib,urllib.request,urllib.error
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import r26_events as ev
from r23_acquire import usercode,ids,D as PREV,RAW,BASE,DEADLINE,read,J,h,put
D=Path('runs/R26'); ARMS=('user','pair','last','episode','misbind');GAPS=(0,4)

def subset():
    b=(PREV/'held/val.csv').read_bytes();assert h(b)==RAW
    available=list(csv.DictReader(io.StringIO(b.decode('utf8'))));users=sorted({usercode(v['persona_id']) for v in available});chosen=users[96:192]
    assert len(users)==735 and users[:96]==read(PREV/'dataset.json')['sampled'] and len(chosen)==96 and not set(chosen)&set(users[:96])
    selected=[row for row in available if usercode(row['persona_id'])in chosen];assert len(selected)==285
    return selected,chosen

def frozen():
    r,ids_=subset();spec=dict(version='R26_binding_1',title='Does a reply help to locate a retracted record without being treated as a user preference?',people=ids_,val=RAW,source=BASE,credit='PersonaMem v2, Bowen Jiang et al., CC BY 4.0. Public text validation. Dialogue subsequence timing modified only for a counterfactual diagnostic.',
        account='First 96 personas used only for development. 51/51 gold reversals there immediately follow the target user turn. On these, user-only lexical 12/51; with associated assistant reply 47/51; additional weighted episode variant 37/51; previous turn 51/51. Pair binding chosen before running on the next 96 hash-selected personas.',
        design='Retrieve the predecessor of an observed explicit withdrawal among all earlier candidate user turns. Assistant text is solely a retrieval key within a user-linked episode, never by itself a preference or permission. Selection never sees the downstream question, choices, system prompt, person ID or reference snippet. Reorder the same history in a paired counterfactual: move the last four prior nonwithdrawal episodes to the end of the prefix, no new content or future evidence. Unavailable cases not counted in paired stress rate; exact denominator disclosed. This reorders only the search index, not an end-to-end conversational simulation.',
        label='Only annotated ask_to_forget events, with both source turns located by exact match after blind decisions. Missing or ambiguous gold joins are counted as failures on natural, reported separately. These annotations are not proof of the complete semantic deletion scope. Wrongly addressing another record counts as collateral damage; abstentions count wrong.',
        primary='All delayed pairs, paired comparison of simple episode lexical (pair) vs latest eligible turn, vs user-only lexical and vs the same paired lexical with assistant responses rotated by one among eligible records. Also report the preexisting weighted variant. 20000 participant-clustered bootstrap draws seed 2626, Bonferroni over 3. Require >=.85 accuracy and >.02 gain with positive simultaneous lower bound vs all three delayed controls. Report natural lag, rate, false binds, no-change rate, upper limits and all control outcomes. Natural noninferiority vs recency also required within 2 points before suggesting automatic application. Never actual deletion or a leaderboard claim.',
        programs={k:h(Path(k).read_bytes())for k in ('r26_external.py','r26_events.py','r25_withhold.py','r23_acquire.py')})
    return J(spec)

def fetch():
    ev.tests();b=frozen();put(D/'protocol.json',b);print('FROZEN',h(b),flush=True)
    rows,people=subset();loc={}
    for r in rows:
        p=usercode(r['persona_id']);path=r['chat_history_32k_link'];assert ev.re.fullmatch(r'data/chat_history_32k/[a-zA-Z0-9_-]+\.json',path)
        assert loc.setdefault(p,path)==path
    assert len(set(loc.values()))==96
    def one(p):
        if time.time()>DEADLINE-150:raise TimeoutError
        file=D/'hist'/(p+'.json')
        if not file.exists():
            with urllib.request.urlopen(urllib.request.Request(BASE+loc[p],headers={'User-Agent':'remem24-external-validation/1.0'}),timeout=35)as res:
                body=res.read(4*1024*1024);assert len(body)<4*1024*1024 and res.status==200
            doc=json.loads(body);m=[]
            for z in doc['chat_history']:
                if z['role']=='system':continue
                assert z['role']in ('user','assistant') and isinstance(z['content'],str);m.append([z['role'],z['content']])
            assert m;put(file,J(dict(source=h(body),messages=m)))
        return p,h(file.read_bytes())
    rec={}
    with ThreadPoolExecutor(3) as ex:
        for i in range(0,len(people),6):
            rec.update(ex.map(one,people[i:i+6]));print('signed',len(rec),'of',len(people),flush=True)
    assert len(rec)==96;put(D/'histories.json',J(rec))

def all_events():
    assert frozen()==(D/'protocol.json').read_bytes();hmap=read(D/'histories.json');recs={}
    for p in read(D/'protocol.json')['people']:
        file=D/'hist'/(p+'.json');assert h(file.read_bytes())==hmap[p];recs[p]=ev.episodes(read(file)['messages'])
    return recs

def blind():
    # Compute answers for EVERY observable withdrawal. A shift-independent prediction for every eligible four-place permutation follows from symmetric text features and the strict no-tie rule. Verify it after sealing.
    preds={}
    for p,hist in all_events().items():
        pred={};user_docs={i:ev.features(u)for i,u,a in hist};pair_docs={i:ev.features(u+' '+a)for i,u,a in hist}
        for j,(turn,text,answer)in enumerate(hist):
            if not ev.WITHDRAW.match(text):continue
            prior=hist[:j];active=[r for r in prior if not ev.WITHDRAW.match(r[1])];labels=ev.identify(prior,text)
            rotated=[(i,u,active[(z+1)%len(active)][2])for z,(i,u,a)in enumerate(active)]
            labels['misbind']=ev.identify(rotated,text)['pair'];assert set(labels)==set(ARMS)
            assert all(i is None or i<turn for i in labels.values())
            # Given a set of possible targets, precommit every delayed recency answer without knowing the true target.
            potential={}
            for addr,u,a in active:
                shifted=ev.change_order(prior,addr,4)
                if shifted is None:continue
                assert set(shifted)==set(prior);last=next(i for i,u,a in reversed(shifted)if not ev.WITHDRAW.match(u))
                potential[str(addr)]=last
            pred[str(turn)]={'choice':labels,'last_if_delayed':potential}
        preds[p]=pred
    put(D/'decisions.json',J(preds));put(D/'seal.json',J({k:h((D/k).read_bytes())for k in ('protocol.json','decisions.json','histories.json')}));print('SEALED',sum(len(v)for v in preds.values()),h(J(preds)),flush=True)

def estimate():
    for k,v in read(D/'seal.json').items():assert h((D/k).read_bytes())==v
    observed=all_events();pred=read(D/'decisions.json');data,people=subset();natural=[];shifted=[];lag=collections.Counter();events=set();excluded=collections.Counter();keys=set()
    for r in data:
        if r['pref_type']!='ask_to_forget':continue
        p=usercode(r['persona_id']);hist=observed[p];gold=[x['content']for x in json.loads(r['related_conversation_snippet'])if x['role']=='user'];assert ids(r)not in keys;keys.add(ids(r))
        positions=[[j for j,x in enumerate(hist)if x[1]==val]for val in gold]
        if len(positions)!=2 or not all(len(z)==1 for z in positions) or positions[0][0]>=positions[1][0]:
            excluded['unmatched_reference']+=1;natural.append((p,{a:-1 for a in ARMS}));continue
        before,now=(v[0]for v in positions);origin=hist[before][0];turn=hist[now][0]
        assert (p,turn)not in events;events.add((p,turn));lag[now-before]+=1
        if str(turn)not in pred[p]:
            excluded['missed_event']+=1;natural.append((p,{a:-1 for a in ARMS}));
            if ev.change_order(hist[:now],origin,4)is not None:shifted.append((p,{a:-1 for a in ARMS}))
            continue
        single=pred[p][str(turn)];raw=single['choice'];post=ev.change_order(hist[:now],origin,4)
        def grade(row):return {a:(-1 if v is None else int(v==origin)) for a,v in row.items()}
        natural.append((p,grade(raw)))
        if post is None:excluded['few_predecessors']+=1;continue
        compare=ev.identify(post,hist[now][1]);adjust=dict(raw,last=single['last_if_delayed'][str(origin)])
        assert all(compare[a]==adjust[a] for a in compare)
        # Keep the deliberately damaged binding fixed, i.e. reorder already paired records, not the corrupted link-generation stage.
        shifted.append((p,grade(adjust)))
    def metrics(records):
        assert records;return {a:dict(correct=sum(z[a]==1 for p,z in records),wrong_target=sum(z[a]==0 for p,z in records),defer=sum(z[a]==-1 for p,z in records),total=len(records))for a in ARMS}
    nat=metrics(natural);delay=metrics(shifted);assert len(natural)==len(keys)
    clients=sorted({p for p,z in shifted});n=len(clients);pidx=np.array([clients.index(p)for p,z in shifted]);draws=np.random.default_rng(2626).integers(0,n,(20000,n));den=np.bincount(pidx)[draws].sum(1);results={}
    for arm in ('last','user','misbind'):
        v=np.array([int(z['pair']==1)-int(z[arm]==1)for p,z in shifted]);lo,hi=np.quantile(np.bincount(pidx,weights=v)[draws].sum(1)/den,[.025/3,1-.025/3]);results[arm]=dict(gain=float(v.mean()),interval=[float(lo),float(hi)],wins=int((v>0).sum()),losses=int((v<0).sum()),passed=bool(lo>0 and v.mean()>.02))
    adequate=delay['pair']['correct']>=.85*len(shifted)and all(v['passed']for v in results.values());stable=nat['pair']['correct']>=nat['last']['correct']-.02*len(natural)
    stat=dict(natural=nat,delayed=delay,lag=lag,excluded=excluded,comparisons=results,people=n,natural_people=len({p for p,z in natural}),stress=adequate,within_two_points=stable,passed=stable and adequate,seal=h((D/'seal.json').read_bytes()),public_sota=False,scope='Antecedent localization only. These labels do not certify whole-system erasure or identify partial corrections. Delayed readings artificially remove the timing shortcut.')
    put(D/'metrics.json',J(stat));print('RESULT',stat)
if __name__=='__main__':
    if sys.argv[1]=='acquire':fetch()
    elif sys.argv[1]=='blind':blind()
    elif sys.argv[1]=='score':estimate()
    else:raise ValueError('stage')
