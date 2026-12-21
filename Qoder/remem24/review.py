"""Reproducible local analysis for R07/R08. Scoring is separated from prediction.
Never select answers per item. `review.py formal` needs two sealed disjoint partitions.
"""
from __future__ import annotations
import argparse,json,collections,math
from pathlib import Path
import score
from worker import dump,stable,sha,load

P=Path('runs')


def read(path):return json.loads(path.read_bytes(),object_pairs_hook=score.unique_object)


def summarize(tag,report):
    assert report['ok']
    for k,r in report['by_split'].items():
        print(tag,k,r['correct'],r['total'],'F1',round(r['macro_f1'],3),'recall',[round(r['recall'][a],3) for a in 'ABC'],'invalid',r['invalid'],
              'paired pp',round(100*r['delta']['accuracy'],2),[round(100*x,1) for x in r['delta']['accuracy_ci95']])
    if len(report['by_split'])>1:print('paired pooled',tuple(round(v,4) for v in report['overall']['delta']['accuracy_ci95']))


def sealed_set(d,gold):
    spec=read(d/'manifest.json');seal=read(d/'seal.json')
    for f,h in {**spec['files'],**seal}.items(): assert sha((d/f).read_bytes())==h
    return score.load_predictions(d/'prediction.jsonl',gold),spec


def formal():
    g=score.load_gold('private/gold.json');a,ex=sealed_set(P/'R08formalE',g);b,im=sealed_set(P/'R08formalI',g)
    assert ex['policy']==im['policy']==read(P/'R08E'/'manifest.json')['policy']==read(P/'R08I'/'manifest.json')['policy']
    assert not a.keys()&b.keys() and len(a)==len(b)==150
    for answers,split,m in [(a,'explicit_single',ex),(b,'implicit_single',im)]:
        assert set(answers)=={k for k,v in g.items() if v['split']==split}
        assert sha((Path('blind')/(split+'.jsonl')).read_bytes())==m['source'][split+'.jsonl']
    pr=a|b;systems={'R03':P/'FormalState/end_pred.jsonl','direct2':P/'FormalBase/direct.jsonl'}
    root=P/'R08';root.mkdir(exist_ok=True)
    stable(root/'all.jsonl',b''.join(dump(dict(id=i,pred=v)) for i,v in sorted(pr.items())))
    for name,path in systems.items():
        reference=score.load_predictions(path,g);assert set(reference)==set(pr)
        r=score.evaluate(g,pr,reference,['explicit_single','implicit_single']);summarize(name,r)
        r['design']={'source':ex['engine'],'policy':ex['policy'],'comparator':name,'paired_vs_paper':False,'same_backbone_ablation':False,'pretraining_contamination':'unknown: public test','inputs_shared_across_splits':True,'previous_runs_saw_aggregate_scores':True}
        for k,v in r['by_split'].items():
            v['gap_to_paper']=.77-v['accuracy'];v['to_120']=120-v['correct'];v['to_128']=128-v['correct']
            print(k,'ci',tuple(round(x,4) for x in v['accuracy_ci95']),'gap_pp',round(100*v['gap_to_paper'],2),'to_120',v['to_120'])
        stable(root/('vs_'+name+'.json'),dump(r))


def triples(gold,pr):
    groups=collections.defaultdict(list)
    for variant in ('explicit','implicit'):
        for r in load(Path('train_dev/dev_'+variant+'.jsonl')):groups[variant,r['question']].append(r['id'])
    stat={}
    for variant in ('explicit','implicit'):
        cases=[v for (s,k),v in groups.items() if s==variant]
        assert len(cases)==36 and all(sorted(gold[k]['labels'] for k in ids)==list('ABC') for ids in cases)
        stat[variant]=dict(n=len(cases),all3=sum(all(pr[i]==gold[i]['labels'] for i in ids) for ids in cases),
                          constant=sum(len({pr[i] for i in ids})==1 for ids in cases))
    # Explicit and implicit data use the same position order, but validate using the frozen source constructor.
    import devset
    build,key=devset.build();explicit=build['dev_explicit'];implicit=build['dev_implicit']
    assert all(key[r['id']]['labels']==gold[r['id']]['labels'] for r in explicit+implicit)
    both=flips=0
    for a,b in zip(explicit,implicit,strict=True):
        assert a['question']==b['question'] and gold[a['id']]['labels']==gold[b['id']]['labels']
        i,j=a['id'],b['id']; flips+=pr[i]!=pr[j]; both+=pr[i]==pr[j]==gold[i]['labels']
    stat['same_pair']={'n':len(explicit),'both':both,'flip':flips}
    return stat


def development():
    g={k:dict(v,cluster=str(v['cluster'])) for k,v in read(Path('train_dev/key.json')).items() if v['split'].startswith('dev_')}
    ext={k:dict(v,cluster='transfer:'+str(v['cluster'])) for k,v in read(Path('private/transfer_key.json')).items()};all_gold=g|ext
    splits=['dev_explicit','dev_implicit'];pred={}
    for name in ('R07','R07ce'):
        d=P/name
        assert read(d/'dev.seal.json')['sha']==sha((d/'dev.jsonl').read_bytes()) and read(d/'seal.json')['weights']==sha((d/'e3.npz').read_bytes())
        pred[name]=score.load_predictions(d/'dev.jsonl',all_gold);assert set(pred[name])==set(all_gold)
    for head in ('end216','end516'):pred[head]=score.load_predictions(P/'R03'/(head+'.jsonl'),all_gold)
    report={}
    for primary,comparison in [('R07','R07ce'),('R07','end216'),('R07','end516'),('R07ce','end216')]:
        name=primary+'-vs-'+comparison
        r=score.evaluate(all_gold,pred[primary],pred[comparison],splits);summarize(name,r)
        transfer=score.evaluate(all_gold,pred[primary],pred[comparison],['transfer']);summarize(name,transfer)
        report[name]=dict(dev=r,transfer_diagnostic=transfer)
    for suff in 'EI':
        pr,_=sealed_set(P/('R08'+suff),g);pred.setdefault('QoderR08',{}).update(pr)
    report['triples']={n:triples(g,p) for n,p in pred.items()}
    r=report['R07-vs-end216']['dev'];report['R07_eligible']=min(s['accuracy'] for s in r['by_split'].values())>.557 and r['overall']['delta']['accuracy_ci95'][0]>0
    print('paired intervention',report['triples'],'eligible',report['R07_eligible'])
    stable(P/'R07'/'ablation.json',dump(report))


def behavior_summary(files,field):
    import behavior,falsify
    records=[json.loads(line) for p in files for line in p.read_bytes().splitlines()]
    ans={r['id']:r[field] for r in records};assert len(records)==len(ans)
    needed={r['id'] for r in behavior.make()};control={r['id'] for r in falsify.make()};assert set(ans)==needed|control
    act=behavior.grade({k:ans[k] for k in needed});fact=falsify.grade({k:ans[k] for k in control})
    act.pop('items');fact.pop('items');return dict(actions=act,evidence=fact)


def acts():
    data={}
    for tag,files,field in [('direct2',[P/'localActs/out.jsonl'],'plain'),('direct15',[P/'act15/out.jsonl',P/'false15/out.jsonl'],'plain')]:
        r=behavior_summary(files,field);data[tag]=r;a=r['actions'];f=r['evidence']
        print(tag,a['both_correct'],a['n_groups'],a['all_four_correct_rate'],f['science']['all_three'],f['preference']['both'],f['overall'])
    stable(P/'action_anchors.json',dump(data))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['formal','dev','acts']);a=p.parse_args()
    {'dev':development,'formal':formal,'acts':acts}[a.mode]()
