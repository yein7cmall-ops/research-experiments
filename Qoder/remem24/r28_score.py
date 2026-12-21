"""Only score a sealed one-shot evaluation. No scores are consumed by predictors."""
from collections import Counter,defaultdict
from pathlib import Path
import json,sys,itertools
import numpy as np
from r28_multitest import D,FILES,MAP,check_lock,put,read,lines,H,J,src,norm,parse
import score
LOCK='c16068b0cf9e0a1e48204401ee44ba81564ae9d62e408c957aad30d683803fda'
REFERENCES={'E':{'exact':.31,'micro':.70},'I':{'exact':.23,'micro':.65}}

def verified():
    spec=check_lock();assert H(J(spec))==LOCK;seal=read(D/'seal.json');assert seal['protocol']==LOCK and seal['n']==300
    ix=read(D/'order.json');decisions=read(D/'prediction.json');observed=lines(D/'observations.jsonl');by={q['stimulus']:q for q in observed}
    assert len(observed)==len(by)==298 and H(J(decisions))==seal['predictions']and H((D/'observations.jsonl').read_bytes())==seal['observations']
    assert set(seal['outputs'])==set(spec['inputs']);ids=set();errors={}
    for k,digest in seal['outputs'].items():
        raw=(D/(k+'.out')).read_bytes();assert H(raw)==digest
        items=lines(D/(k+'.jsonl'));tags,err=parse(raw,items);assert len({norm(q['request'])for q in items})==len(items)
        if err:errors[k]=err
        for j,(item,uid,tag) in enumerate(zip(items,ix['order'][k],tags,strict=True),1):
            assert item['n']==j and uid not in ids;ids.add(uid)
            sig=H(J([item['request'],item['evidence']]));assert by[sig]==dict(tag=k[0],stimulus=sig,codes=tag)
            assert decisions[uid]==''.join(MAP.get(a,'?')for a in tag)
    assert len(ids)==298 and set(decisions)==ids|set(ix['aliases']) and errors==seal['errors']
    for uid,k in ix['aliases'].items():assert decisions[k]==decisions[uid]
    return decisions,ix,seal

def interval_metrics(rows,draw):
    # columns: count questions, count positions, exact, slot-right, all-ignore-exact, all-ignore-slot-right
    blocks=np.array(rows,dtype=float);summed=blocks[draw].sum(axis=1);total=blocks.sum(0)
    def bounds(x,tails):return np.quantile(x,[tails,1-tails],method='linear').tolist()
    def result(col,den):
        acc=summed[:,col]/summed[:,den];base=summed[:,col+2]/summed[:,den];return dict(estimate=float(total[col]/total[den]),baseline=float(total[col+2]/total[den]),
            ci95=bounds(acc,.025),lower_adjusted=bounds(acc,.025/4)[0],delta=float((total[col]-total[col+2])/total[den]),simultaneous_ci95_delta=bounds(acc-base,.025/4))
    return {'exact':result(2,0),'micro':result(3,1)}

def summarize(gold,pred,tag,ix):
    expected=REFERENCES[tag];orders=sorted(k for k,v in gold.items()if v['split']==FILES[tag]);assert len(orders)==150
    groups=defaultdict(list);repeated=set(ix['aliases']);inactive=set(ix['overlap'][tag]);details=Counter();category=Counter();category_hits=Counter();truth_classes=Counter()
    for uid in orders:
        item=gold[uid];y=item['labels'];a=pred[uid];assert len(a)==len(y)
        groups[item['cluster']].append(uid);truth_classes.update(y)
        all_ignore=not y.strip('A');case='ignore_only' if all_ignore else 'has_active';category[case]+=1;category_hits[case]+=int(a==y)
        details['rescued_questions']+=a==y and not all_ignore;details['damaged_questions']+=a!=y and all_ignore
        details['rescued_slots']+=sum(x==v and x!='A'for x,v in zip(y,a));details['damaged_slots']+=sum(x=='A' and x!=v for x,v in zip(y,a))
        details['predicted_all_ignore']+=not a.strip('A');details['predicted_no_ignore']+='A'not in a
    assert len(groups)==50 and len(inactive)==8 and inactive<=set(groups) and truth_classes==Counter(A=641,B=79,C=83)
    def point(ids):
        assert ids;return score.summarize([score.cluster_row(gold,ids,pred)])
    rows=[]
    for c,ids in sorted(groups.items()):
        y=[gold[u]['labels']for u in ids];a=[pred[u]for u in ids];z=point(ids)
        rows.append([len(ids),sum(map(len,y)),sum(v==w for v,w in zip(a,y)),z['correct'],sum(not v.strip('A') for v in y),sum(v.count('A') for v in y)])
    rng=np.random.default_rng(2828);sample=rng.integers(0,len(groups),size=(20000,len(groups)));ci=interval_metrics(rows,sample)
    actual=point(orders);control=score.summarize([score.cluster_row(gold,orders,{k:'A'*len(gold[k]['labels'])for k in orders})])
    assert actual['correct']-641==details['rescued_slots']-details['damaged_slots'] and actual['multi_correct']-control['multi_correct']==details['rescued_questions']-details['damaged_questions']
    assert ci['exact']['estimate']==actual['multi_exact_match'] and ci['micro']['estimate']==actual['accuracy'] and ci['micro']['baseline']==641/803
    checks={}
    for measure,v in ci.items():
        v.update(printed_reference=expected[measure],difference_from_reference=v['estimate']-expected[measure])
        checks[measure+'_vs_ignore']=v['delta']>.02 and v['simultaneous_ci95_delta'][0]>0
        checks[measure+'_vs_published_point']=v['difference_from_reference']>.02 and v['lower_adjusted']>expected[measure]
    checks.update(coverage=actual['invalid']==0,class_recall=min(actual['recall'][k]for k in 'BC')>=.5)
    fresh=point([k for k in orders if gold[k]['cluster']not in inactive]);dedup=point([k for k in orders if k not in repeated]);nonshared=point([k for k in orders if gold[k]['cluster']not in inactive and k not in repeated]);
    assert fresh['questions']<150 and dedup['questions']==(148 if tag=='E'else 150)
    return dict(clusters=len(groups),observed=actual,all_ignore=control,intervals=ci,checks=checks,gain_loss=details,by_type={k:[category_hits[k],category[k]]for k in category},unshared_questions=fresh,deduplicated=dedup,unshared_dedup=nonshared,
        duplicate_conflicts=sum(gold[k]['labels']!=gold[r]['labels']for k,r in ix['aliases'].items()if k in orders),class_counts=truth_classes)

def run():
    pred,ix,seal=verified()
    # Exact public source digests and ID alignment were verified independently by prepare.py --verify. Now and only now open the sealed scorer key.
    gold_all=score.load_gold(Path('private/gold.json'));gold={k:v for k,v in gold_all.items()if v['split']in FILES.values()};assert set(gold)==set(pred)
    for tag in FILES:
        for row in src(tag):
            val=gold[row['id']];assert val['cluster']==H(norm(row['question']).encode())and val['split']==FILES[tag]
    result={tag:summarize(gold,pred,tag,ix)for tag in FILES};passed=not seal['errors'] and all(all(o['checks'].values())for o in result.values())
    report=dict(experiment='R28 multi discriminative transfer, locked R08 policy',source=H(J(seal)),scorer=H(Path(__file__).read_bytes()),results=result,format_errors=seal['errors'],predefined_numeric_criteria_passed=passed,definitive_sota=False,
        caveats='One Qoder declaration per ordered instance. Batched, model build and RNG not pinned. 50 clusters per split, eight requests shared with previous single benchmark. Point references are reported in original paper, not independently paired predictions. Multiple memory discrimination is not generated-response success and not an end-to-end update experiment.')
    put(D/'metrics.json',J(report))
    for name,item in result.items():
        show=lambda s: (s['multi_correct'],s['questions'],s['correct'],s['total'])
        print(name,'exact, rows, slots right, all slots:',show(item['observed']),'always A',show(item['all_ignore']),'unshared',show(item['unshared_questions']),'de-dup',show(item['deduplicated']),'macro_f1',round(item['observed']['macro_f1'],5),'recall',item['observed']['recall'],'CI',item['intervals'],'checks',item['checks'],'conflicting duplicates',item['duplicate_conflicts'])
    print('predefined numeric gate',passed,'seal',report['source'])
if __name__=='__main__':run()
