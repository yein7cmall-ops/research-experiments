"""Local scoring only. Check each arm against its own control, no inference."""
from pathlib import Path
import json,collections,sys
from worker import load,stable,dump,sha
from review import read,sealed_set,summarize,behavior_summary
import score,pair_eval
P=Path('runs')


def run_result(name):
    p=P/name;seal=read(p/'seal.json')
    assert seal['lock']==sha((p/'manifest.json').read_bytes()) and seal['sha']==sha((p/'out.jsonl').read_bytes())
    return p/'out.jsonl'


def schema():
    g=score.load_gold('private/unseen_policy_key.json');assert len(g)==144 and len({v['cluster'] for v in g.values()})==24
    return g


def triple(g,pr):
    groups=collections.defaultdict(list)
    for k,it in g.items():groups[it['cluster'],it['split']].append(k)
    assert len(groups)==48 and all(sorted(g[k]['labels'] for k in ids)==list('ABC') for ids in groups.values())
    return {s:sum(all(pr[k]==g[k]['labels'] for k in ids) for (c,t),ids in groups.items() if t==s) for s in ('unseen_explicit','unseen_implicit')}


def local():
    g=schema();ref=score.load_predictions(run_result('R08ref'),g);candidate=score.load_predictions(run_result('R08hold'),g)
    assert set(candidate)==set(ref)==set(g)
    result={};pred={}
    for name in ('R07','R07ce'):
        d=P/name;assert read(d/'unseen.seal.json')['sha']==sha((d/'unseen.jsonl').read_bytes());pred[name]=score.load_predictions(d/'unseen.jsonl',g)
    for name,a,b in [('R07-CE',pred['R07'],pred['R07ce']),('R08Mini-raw',candidate,ref)]:
        r=score.evaluate(g,a,b);summarize(name,r);r['all3']=triple(g,a);r['baseline_all3']=triple(g,b);print('all3',r['all3'],r['baseline_all3']);result[name]=r
    dev={k:dict(v,cluster=str(v['cluster'])) for k,v in read(Path('train_dev/key.json')).items() if v['split'].startswith('dev_')}
    dev.update({k:dict(v,cluster='ext'+str(v['cluster'])) for k,v in read(Path('private/transfer_key.json')).items()})
    dev_pr=score.load_predictions(run_result('R08Mini'),dev)
    # Reuse exclusively the original one-pass raw arm, never the legacy aggregate fields.
    original={x['id']:x['direct'] for x in map(json.loads,(P/'localDev/out.jsonl').read_bytes().splitlines()) if x['id'] in dev}
    splits=['dev_explicit','dev_implicit'];r=score.evaluate(dev,dev_pr,original,splits=splits);summarize('MiniCPM development',r);result['policy_dev']=r
    result['eligible']=min(v['accuracy'] for v in r['by_split'].values())>=.6
    print('gate',result['eligible'],'codes',collections.Counter(y['codes'] for y in map(json.loads,run_result('R08Mini').read_bytes().splitlines())))
    result['actions']=behavior_summary([run_result('R08acts')],'act');a=result['actions']['actions'];f=result['actions']['evidence']
    print('behavior',a['both_correct'],a['all_four_correct_rate'],'science all',f['science']['all_three'],'prefs',f['preference']['both'],'all',f['overall'])
    stable(P/'R08Mini'/'report.json',dump(result))


def semantic():
    g=schema();pr={};policy=read(P/'R08formalE/manifest.json')['policy']
    for s in 'EI':
        x,spec=sealed_set(P/('R08new'+s),g);assert not set(x)&set(pr) and spec['policy']==policy;pr.update(x)
    assert set(pr)==set(g);r=score.evaluate(g,pr);assert r['ok'];r['all3']=triple(g,pr)
    print('Qoder outside',[(name,x['correct'],x['total'],x['accuracy_ci95'],x['macro_f1']) for name,x in r['by_split'].items()],'triples',r['all3'])
    stable(P/'R08outside'/'report.json',dump(r))


def logs():
    d=P/'R09hold';spec=read(P/'R09/holdout_design.json');meta=read(d/'freeze.json')
    assert spec['op_hash']==meta['op_head'] and spec['source_scripts']==meta['scripts']
    for name,h in read(d/'seal.json').items():assert sha((d/name).read_bytes())==h
    refs={'raw':P/'R05hold/direct.jsonl','R06':P/'R06hold/pred.jsonl','fields':d/'fields_only.jsonl','overwrite':d/'overwrite.jsonl'}
    reports={}
    for name,f in refs.items():
        with open('private/holdout_log_key.json',encoding='utf8') as key,(d/'pred.jsonl').open() as c,f.open() as base:r=pair_eval.evaluate(key,c,base)
        o=r['overall'];print(name,o['candidate']['correct'],o['candidate']['items'],o['candidate']['invalid'],o['candidate']['both_correct'],o['candidate']['pairs'],o['baseline']['correct'],o['baseline']['both_correct'],o['comparison']['both_correct_rate'])
        reports[name]=r;stable(d/('vs_'+name+'.json'),dump(r))
    m=reports['R06']['overall']['comparison']['both_correct_rate'];passed=m['delta']>.02 and m['ci95'][0]>0 and reports['overwrite']['overall']['comparison']['both_correct_rate']['ci95'][0]>0
    print('holdout qualifies',passed);stable(d/'decision.json',dump(dict(passed=passed,plan=sha((P/'R09/holdout_design.json').read_bytes()))))

if __name__=='__main__':{'semantic':semantic,'local':local,'logs':logs}[sys.argv[1]]()
