"""Verify R16, diagnose one-sided shortcuts, and verify the capacity of 3x3 panels.
Read only synthetic training/development; no access to RPEval. No model inference.
Run in remem24 with Python 3.12, NumPy and scikit-learn (SciPy for optional LP).
"""
from pathlib import Path
import argparse,json,itertools,hashlib
from collections import defaultdict,Counter
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import RidgeClassifier
from methods import history
from readout import norm

ROOT=Path(__file__).resolve().parent
RUNS=ROOT/'runs';D=RUNS/'R16';OUT=RUNS/'relation_audit'

def require(cond,why):
    if not cond:raise ValueError(why)

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def read(p):return json.loads(p.read_bytes())

def rows(p):return list(map(json.loads,p.read_bytes().splitlines()))

def save(p,data):
    body=(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if p.exists():require(p.read_bytes()==body,'conflicting audit')
    else:
        with p.open('xb') as f:f.write(body)


def exact_limit(lp=False):
    # Each label in a 3x3 Latin table occupies precisely one position per row
    # and column. If >=8 cells are correct two classes are flawless. For their
    # score difference d(i,j)=u(i)+v(j), the sums on both classes are equal;
    # predicting both perfectly requires one sum strictly larger, impossible.
    # A fixed total tie order is reducible to an arbitrarily small intercept.
    y=np.add.outer(np.arange(3),np.arange(3))%3
    a=np.array([[-1,0,-1],[-4,-1,0],[1,0,-3]])
    b=np.array([[4,2,0],[0,0,0],[-4,-2,0]])
    logits=a[:,None,:]+b[None,:,:]
    correct=(logits.argmax(2)==y);require(int(correct.sum())==7,'witness failed')
    tables=0
    for perms in itertools.product(itertools.permutations(range(3)),repeat=3):
        target=np.array(perms)
        if not np.all(np.sort(target,axis=0)==np.arange(3)[:,None]):continue
        # Check all Latin squares are row/column/output permutations of the representative.
        equivalent=any(np.array_equal(y[list(px),:][:,list(py)],target) for px in itertools.permutations(range(3)) for py in itertools.permutations(range(3)))
        require(equivalent,'non-equivalent Latin panel');tables+=1
    require(tables==12,'Latin panel count')
    result=dict(independent_one_side_max=3,additive_max=7,total=9,latin_variants=tables,
        assumptions='Scores f_c(question) + g_c(memory), fixed tie priority, one decision per pair and no batch information. Not an upper bound on RPEval.',
        witness_row=a.tolist(),witness_column=b.tolist(),truth=y.tolist(),prediction=logits.argmax(2).tolist())
    if lp:
        from scipy.optimize import linprog
        constraints=[]
        for i,j in itertools.product(range(3),repeat=2):
            inequalities=[]
            for k in range(3):
                if k==y[i,j]:continue
                e=np.zeros((6,3));e[i,k]=e[j+3,k]=1;e[i,y[i,j]]=e[j+3,y[i,j]]=-1
                inequalities.append(e.reshape(-1))
            constraints.append(inequalities)
        systems={}
        for n in [9,8,7]:
            status=[]
            for subset in itertools.combinations(range(9),n):
                A=np.array(constraints)[list(subset)].reshape(-1,18)
                r=linprog(np.zeros(18),A_ub=A,b_ub=-np.ones(len(A)),bounds=(None,None),method='highs')
                require(r.status in (0,2),'lp did not decide');status.append(r.status)
            require((0 in status)==(n==7),'LP contradiction');systems[str(n)]={'subsets':len(status),'feasible':status.count(0)}
        result['lp']=systems
    return result


def verify_updates():
    seal=read(D/'sealed.json');spec=read(D/'lock.json');cache=read(D/'cache.json');metrics=read(D/'metrics.json')
    require(sha(D/'sealed.json')==metrics['seal'] and sha(D/'cache.json')==seal['cache'] and sha(D/'lock.json')==seal['lock']==cache['lock'],'seal')
    for k,h in {**seal['outputs'],**spec['queues']}.items():require(sha(D/k)==h,k)
    source=spec['source'];checkpoints={}
    for name in ('state2','R03extra','R16cache'):
        directory=RUNS/name;cfg=sha(directory/'manifest.json');finish=read(directory/'done.json')
        require(cfg==finish['lock'],'cache input')
        for j in range(finish['chunks']):
            p=directory/f'chunk{j:05}.npz';expected=cache['hashes'][p.name] if name=='R16cache' else source[name+'/'+p.name]
            require(sha(p)==expected,'changed shard')
            with np.load(p,allow_pickle=False)as z:
                end=z['h'][:,:,2,:].astype(np.float32);end=norm(end).reshape(len(end),-1)
                require(str(z['lock'])==cfg and not z['slot'].any(),'non-single')
                for k,v in zip(z['ids'].tolist(),end,strict=True):
                    require(k not in checkpoints,'duplicate ID');checkpoints[k]=v
    with np.load(RUNS/'R03/single_head.npz',allow_pickle=False)as z:
        original=z['w'];ids=list(checkpoints);X=norm((np.stack(list(checkpoints.values()))-z['mu'])/z['scale']).astype(float)
    loc={i:k for k,i in enumerate(ids)};require(len(loc)==1470,'n')
    def arr(which):return X[[loc[x]for x in which]]
    # Independent public-free grouping, using separately exported synthetic training metadata.
    gold=read(ROOT/'private/rich_train_key.json');training_only=read(ROOT/'train_dev/key.json')|read(ROOT/'private/teach_key.json')|gold
    original_ids=[i for i,m in training_only.items() if m['split'].startswith(('train_','teach_'))]
    require(len(original_ids)==516,'anchor set');y=lambda ks:np.array(['ABC'.index(training_only[i]['labels']) for i in ks])
    fixed=(arr(original_ids)@original).argmax(1)==y(original_ids)
    tracked=[i for i,ok in zip(original_ids,fixed,strict=True) if ok];count0=len(tracked)
    arm_keys=('fixed','pooled','free','protected');w={a:original for a in arm_keys};old_ids=set(original_ids)
    progress={};primary={k:Counter()for k in arm_keys};anchor_drift=0
    for stage in ['home','art','work']:
        q=read(D/(stage+'_queue.json'));before=read(D/(stage+'_before.json'))['pred'];post=read(D/(stage+'_after.json'))
        require(len(set(q))==180 and not old_ids.intersection(q),'label timing overlap');old_ids.update(q)
        keys=defaultdict(list)
        for i in q:keys[gold[i]['cluster'],gold[i]['split']].append(i)
        require(len(keys)==60 and all(sorted(gold[x]['labels']for x in z)==list('ABC')for z in keys.values()),'invalid control')
        with np.load(D/(stage+'_heads.npz'),allow_pickle=False)as weights:next_w={k:weights[k] for k in weights.files}
        require(all(np.array_equal(next_w['fixed'],original) for _ in [1]),'reference changed')
        for arm in arm_keys:
            for subset,W,observed in ((q,w[arm],before[arm]),(q,next_w[arm],post['train'][arm]),(read(D/'diag_queue.json'),next_w[arm],post['diag'][arm])):
                assert_equal={k:'ABC'[j] for k,j in zip(subset,(arr(subset)@W).argmax(1),strict=True)}
                require(assert_equal==observed,stage+' '+arm+' independent score mismatch')
            if stage!='home':
                hits={k:before[arm][k]==gold[k]['labels']for k in q}
                primary[arm].update(n=len(q),hits=sum(hits.values()),triples=sum(all(hits[i]for i in g)for g in keys.values()))
        drift=float(np.max(np.abs(arr(tracked)@(w['protected']-next_w['protected']))));anchor_drift=max(drift,anchor_drift)
        require(drift<1e-7,'retained examples changed')
        locked=[i for i in q if post['train']['protected'][i]==gold[i]['labels']];tracked+=locked
        require(len(tracked)==post['audits']['protected']['protected_after'],'anchor count')
        progress[stage]=dict(monitored=len(tracked),new_locks=len(locked),max_drift=drift)
        w=next_w
    require(not old_ids.intersection(read(D/'diag_queue.json')),'dev inadvertently trained')
    for a,v in primary.items():require(all(metrics['primary'][a][k]==v[k] for k in ['n','hits','triples']),'metric mismatch')
    return dict(verified_ids=len(ids),old_protected=count0,stages=progress,max_change=anchor_drift,primary=primary,source=metrics['seal'])


def partial_input_audit():
    # Negative controls only, no blending into an answer or model selection.
    synth={v['id']:v for v in rows(ROOT/'train_dev/rich_train.jsonl')};key=read(ROOT/'private/rich_train_key.json')
    dev=read(ROOT/'train_dev/key.json');dsets={f:rows(ROOT/f'train_dev/dev_{f}.jsonl') for f in ['explicit','implicit']}
    out={}
    for name in ('question_only','history_only'):
        def view(r):return r['question'] if name=='question_only' else history(r['memories'][0])
        def probe(old,new):
            space=TfidfVectorizer(analyzer='char',ngram_range=(1,2));x=space.fit_transform([view(synth[i])for i in old]);learner=RidgeClassifier(alpha=1.,solver='lsqr')
            learner.fit(x,[key[i]['labels']for i in old]);return learner.predict(space.transform([view(r)for r in new]))
        past=[];sequential=Counter();blocks={}
        for tag in ['home','art','work']:
            block=read(D/(tag+'_queue.json'))
            if past:
                preds=probe(past,[synth[i]for i in block]);hits=defaultdict(list)
                for i,pred in zip(block,preds,strict=True):hits[key[i]['cluster'],key[i]['split']].append(key[i]['labels']==pred)
                check=dict(correct=int(sum(map(sum,hits.values()))),total=len(block),triples=sum(all(x)for x in hits.values()),triple_count=len(hits))
                sequential.update(check);blocks[tag]=check
            past.extend(block)
        matched={}
        for variant,items in dsets.items():
            preds=probe(past,items);matched[variant]=int(sum(dev[x['id']]['labels']==p for x,p in zip(items,preds,strict=True)))
            require(matched[variant]==36,'unbalanced input or unexpected leakage')
        out[name]=dict(sequential=sequential,stages=blocks,fully_crossed_correct_of_108=matched)
    return out


def panel(items,gold):
    grid=defaultdict(dict)
    for x in items:
        y=gold[x['id']];k=(x['question'],history(x['memories'][0]));block=grid[str(y['cluster'])]
        require(k not in block,'duplicated cells');block[k]=(x['id'],y['labels'])
    for g in grid.values():
        require(len(g)==9,'missing cells')
        for component in (0,1):
            marginal=defaultdict(list)
            for k,(i,y) in g.items():marginal[k[component]].append(y)
            require(len(marginal)==3 and all(sorted(v)==list('ABC') for v in marginal.values()),'one-sided shortcut allowed')
    return grid


def crossed():
    key=read(ROOT/'train_dev/key.json');result={}
    for mode in ['train','dev']:
        for form in ('explicit','implicit'):
            name=mode+'_'+form;items=rows(ROOT/('train_dev/'+name+'.jsonl'));grid=panel(items,key)
            require(len(grid)==12,'missing group');result[name]=dict(n=len(items),clusters=len(grid))
            if mode=='train':continue
            systems=read(D/'work_after.json')['diag'];systems['end216']={x['id']:x['pred']for x in rows(RUNS/'R01/end.jsonl')}
            agent=RUNS/('R08'+form[0].upper());sealed=read(agent/'seal.json');require(all(sha(agent/f)==h for f,h in sealed.items()),'historical batch changed')
            systems['Qoder_batch_noncomparable']={x['id']:x['pred'] for x in rows(agent/'prediction.jsonl')}
            for tag,a in systems.items():
                per=[sum(a[i]==y for i,y in group.values())for group in grid.values()]
                result[name][tag]=dict(correct=sum(per),higher_than_additive=sum(x>=8 for x in per),perfect=sum(x==9 for x in per),panel_scores=per)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--lp',action='store_true');args=parser.parse_args()
    doc=dict(method='Post-hoc negative controls, not candidates. No private user data, public benchmark items or model inference.',
             script=sha(Path(__file__)),code={k:sha(ROOT/k)for k in ['methods.py','readout.py']},
             stream=verify_updates(),shortcut=partial_input_audit(),certificate=exact_limit(args.lp),panels=crossed(),
             limitations='R16 text-only control uses the preceding new blocks, no 516 anchor bank. Shortcut diagnostic, not matched causal effect. Qoder batch sees other items, so not an independent single-item model. No SOTA claim.')
    OUT.mkdir(exist_ok=True);save(OUT/('confirmed.json' if args.lp else 'counts.json'),doc)
    print('verified',doc['stream']);print('shortcuts',doc['shortcut']);print('capacity',doc['certificate']);
    for variant in ('dev_explicit','dev_implicit'):
        print(variant,[(k,v['correct'],v['higher_than_additive'],v['perfect'])for k,v in doc['panels'][variant].items() if isinstance(v,dict)])

if __name__=='__main__':main()
