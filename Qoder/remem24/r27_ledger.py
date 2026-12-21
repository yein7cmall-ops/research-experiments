"""Build a live-user-only memory BEFORE seeing the current request. Keep assistant words for reference lookup only.
Pilot on public synthetic PersonaMem validation; never call the benchmark test set or access a model answer.
"""
import ast,json,random,sys,collections,math
from pathlib import Path
import r26_external as records
from r26_events import WITHDRAW
from r23_acquire import J,h,put,read,ids,usercode,DEADLINE
from r23_retrieve import render,candidates,select,terms
from r17_prepare import mk_zip

D=Path('runs/R27');S=Path('runs/R26');BASE=Path('runs/R23');ARMS=('none','raw','directive','user','last','pair')

def retire(dialog,choices,mode):
    # Only user-led turns are allowed to change the memory. Every decision uses a past prefix, no target query.
    blocked=set();events=[]
    for pos,(role,text) in enumerate(dialog):
        if role!='user' or not WITHDRAW.match(text):continue
        if mode!='raw':blocked.add(pos)
        if mode in ('user','last','pair'):
            target=choices[str(pos)]['choice'][mode]
            if target is not None:
                assert target<pos and dialog[target][0]=='user' and not WITHDRAW.match(dialog[target][1]);blocked.add(target)
            events.append([pos,target])
    # Blocked values are excluded even from scoring statistics, not just masked in the final text.
    live=[['user',text]for i,(role,text)in enumerate(dialog) if role=='user' and i not in blocked]
    raw_ids=[i for i,(role,text)in enumerate(dialog)if role=='user'and i not in blocked]
    assert len(live)==len(raw_ids)
    return live,raw_ids,events

def build():
    assert (D/'held').is_dir()
    for k,sha in read(S/'seal.json').items():assert h((S/k).read_bytes())==sha
    raw,people=records.subset();decisions=read(S/'decisions.json');history=read(S/'histories.json');assert len(people)==96
    # Serialize goals and choices separately from the policy; the choice order depends only on opaque source ID.
    questions=collections.defaultdict(list);labels={};earlier={v['query']for v in read(BASE/'queries.json')}
    for row in raw:
        person=usercode(row['persona_id']);k=ids(row);q=ast.literal_eval(row['user_query']);assert q['role']=='user';q=q['content']
        opts=[row['correct_answer'],*json.loads(row['incorrect_answers'])];assert len(set(opts))==4
        rnd=random.Random(int(h(('r27-blind:'+k).encode()),16));rnd.shuffle(opts);questions[person].append((k,q,opts))
        assert k not in labels;labels[k]=dict(person=person,answer='ABCD'[opts.index(row['correct_answer'])],category=row['pref_type'],query_overlap=q in earlier)
    source={};payload={};qhash={};trace={};pre=collections.Counter();index={};shapes=collections.Counter()
    for person in people:
        path=S/'hist'/(person+'.json');assert h(path.read_bytes())==history[person];dialog=read(path)['messages']
        for mode in ARMS:
            live,tids,events=retire(dialog,decisions[person],mode);view=candidates(live);docs=view[0]
            if mode not in ('raw','none'):assert all(not WITHDRAW.match(s)for _,s in live)
            if events:trace[person+':'+mode]=events
            for k,q,opts in questions[person]:
                selection=[] if mode=='none' else select(view,q,opts,'union')
                assert selection==([]if mode=='none'else select(view,q,opts[::-1],'union'))
                src=[tids[docs[i][0]]for i in selection];assert len(src)==len(set(src))<=3
                msg=render(q,opts,[docs[i][1]for i in selection]);key=h(J(msg))[:24];assert payload.setdefault(key,msg)==msg
                state=index.setdefault(k,{});assert mode not in state;state[mode]=dict(key=key,turns=src)
                shapes[mode]+=len(src);qhash[k]=h(J([person,q,opts]))
                if mode=='pair':pre['own_exact_query_in_history']+=int(any(q in v for _,v in dialog))
    assert len(labels)==len(index)==285 and all(set(v)==set(ARMS)for v in index.values())
    assert all(not set(v['pair']['turns'])&{j for z in trace.get(labels[k]['person']+':pair',[])for j in z}for k,v in index.items())
    for mode in ARMS:pre['different_vs_'+mode]=sum(v[mode]['key']!=v['pair']['key']for v in index.values())
    pre['known_query']=sum(v['query_overlap']for v in labels.values());pre['query_duplicates']=len(raw)-len({q for group in questions.values()for _,q,_ in group})
    assert pre['own_exact_query_in_history']==0
    put(D/'held/index.json',J(index));put(D/'held/labels.json',J(labels));put(D/'held/events.json',J(trace));body=J(sorted(payload.values()));put(D/'blind.json',body)
    code={x:h(Path(x).read_bytes())for x in ['r27_ledger.py','r23_retrieve.py','r26_external.py','r26_events.py','r25_withhold.py','r23_acquire.py']}
    # Pilot on 2B first. Fixed cross-model replication, no ensembling. Model code is byte-identical to R23 except experiment path.
    engine=(BASE/'r23_reader.py').read_bytes().replace(b'runs/R23',b'runs/R27');assert b'runs/R27'in engine
    put(D/'r27_reader.py',engine);files={'r27_reader.py':engine,'telemetry.py':Path('telemetry.py').read_bytes(),'blind.json':body}
    spec=J(dict(version='R27_1',source='PersonaMem-v2, Bowen Jiang et al., CC BY 4.0, text validation. Second cohort previously used to audit linking; not pristine. No downstream model scores in R26. No test access.',cohort=h((S/'seal.json').read_bytes()),raw=records.RAW,people=len(people),questions=len(index),arms=ARMS,deadline=DEADLINE,n=len(payload),files={k:h(v)for k,v in files.items()},
        labels=h(J(labels)),index=h(J(index)),events=h(J(trace)),queries=h(J(qhash)),source_sha=read(BASE/'spec.json')['source_sha'],code=code,checks=pre,retrieved=shapes,
        question='Does suppressing an entire linked episode BEFORE computing any retrieval statistics prevent withdrawn preferences from influencing the next answer?',
        design='Apply a simulated read-permission change to whole user turns, then run the identical R23 union retriever with public user question and shuffled options, never assistant text. Assistant utterances are used only as record addresses in the pair arm. None=reset; raw=no change; directive=hide commands only; user=link user text; last=previous eligible user, a strong temporal shortcut; pair=link joint text. One frozen call per unique input, no cross-query access or label selection. Equal texts reuse their exact result.',
        primary='Validation-stage independent 2B experiment. 74 ask_to_forget questions from 48 personas. Paired persona resampling, 20k draws seed 2727, Bonferroni over pair vs raw, directive, user, last and none. Require >2 point improvement and lower bound>0 vs raw, directive, user; no loss vs last or none, no overall or nonwithdrawal accuracy decline vs raw. Zero annotated withdrawal or old-source turns exposed and zero false bindings among annotated requests for automatic use. No compensation for abstention with alternatives. Also show overlap-excluded sensitivity.',
        limitations='Previously seen event identities. Synthetic English withdrawal phrases, no control of unobserved duplicates. Assistant linked to the original turn may contain confounds. MCQ options can themselves reveal sensitive information. No physical deletion, no official score. One exact earlier query reported separately.'))
    put(D/'spec.json',spec);print('LOCKED',len(payload),h(spec),pre,shapes)
if __name__=='__main__':build()
