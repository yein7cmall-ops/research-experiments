"""Freeze and evaluate a selected policy once. Test generation and test scoring run separately."""
from .common import *
from .research import sources,evaluate,Environment,TRACKS,proposals
from .registry import Journal,publish,brief,monitor
from .linker import normalize
import subprocess,tempfile,shutil
F=OUT/'freeze';S=OUT/'submission'
def frozen_files():
    return sources()|{str(f.relative_to(ROOT).as_posix()):sha(f) for f in [ROOT/'PUBLIC.md',ROOT/'agent/predict.py',ROOT/'agent/frozen.py',ROOT/'minilm.py',
        ROOT/'agent/score.py',ST/'alias_inventory_natural.json',ST/'trivial_baselines.py']}
def freeze():
    F.mkdir(exist_ok=True,parents=True);policy=F/'policy.json'
    if policy.exists():return validate()
    opts={}
    for k in TRACKS:
        p=OUT/'dev'/k;choice=read(p/'choice.json');h=rows(p/'history.jsonl')
        assert proposals(h)[0] is None and choice['history_sha']==sha(p/'history.jsonl')
        assert read(p/'inputs.json')['sources']==sources()
        assert choice['winner']['mode'] not in ('dense','learned')
        opts[k]=choice
    files=read(ST.parent/'pinned.json')['files']
    for r in files:assert sha(ST.parent/r['path'])==r['hash']
    record=dict(written=now(),frozen_inputs=frozen_files(),release=digest(files),choices=opts,
                uses_external_table_for_main=False,uses_test_keys=False,original_study='https://arxiv.org/html/2611.19752v1')
    save(policy,record);Journal().add('freeze',policy_sha=sha(policy))
    return validate()
def validate():
    sealed=read(F/'policy.json')
    if frozen_files()!=sealed['frozen_inputs']:raise RuntimeError('policy incompatible with frozen version')
    for k,r in sealed['choices'].items():
        if sha(OUT/'dev'/k/'history.jsonl')!=r['history_sha']:raise RuntimeError('development history changed')
    pins=read(ST.parent/'pinned.json')['files']
    assert sealed['release']==digest(pins)
    return sealed
def internal():
    z=validate()
    if (F/'internal.json').exists():return
    d={}
    for k in TRACKS:
        e=Environment(k)
        d[k]={a:evaluate(e,v,'lockbox') for a,v in [('main',z['choices'][k]['winner']),('simple',dict(mode='latest')),('tuned_bm',z['choices'][k]['bm'])]}
    save(F/'internal.json',d)
def predict():
    record=validate()
    if (F/'predictions.json').exists():return read(F/'predictions.json')
    pins={r['path']:r['hash'] for r in read(ST.parent/'pinned.json')['files']}
    # Strip all identifiers, including public Wikidata IDs, from the auxiliary spelling resource.
    table=read(ST/'alias_inventory_natural.json')['test']
    aliases={normalize(r['subject']):sorted({normalize(x) for x in r['natural']}) for r in table.values()}
    index={};j=Journal()
    for track in TRACKS:
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            tmp=Path(tmp);dest=S/track
            for name in ['statements','queries']:
                file=f'{name}_{track}_test.jsonl'
                assert sha(ST/file)==pins['release/'+file]
                shutil.copyfile(ST/file,tmp/file)
            save(tmp/'extra_names.json',aliases)
            trial=record['choices'][track]
            args=[sys.executable,'-B','-m','agent.predict',track,str(tmp),str(dest),json.dumps(dict(winner=trial['winner'],bm=trial['bm']))]
            proc=subprocess.run(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'PYTHONUTF8':'1'})
            if proc.returncode:raise RuntimeError(proc.stderr.decode('utf8','replace')[-1800:])
            index[track]=json.loads(proc.stdout)
            for dense in ['time_rerank','cosine']:
                f=OUT/'minilm/test'/(track+'__'+dense+'.jsonl')
                sub=[dict(query_id=r['query_id'],ranking=r['ranking'][:5]) for r in rows(f)]
                out=dest/(dense+'.jsonl');write_rows(out,sub);index[track][dense]=sha(out)
            j.add('predictions_written',track=track,methods=len(index[track]),sha=digest(index[track]))
            print('predicted',track,len(index[track]),flush=True)
    save(F/'predictions.json',dict(sealed=sha(F/'policy.json'),hashes=index,written=now()))
    return read(F/'predictions.json')
def do(stage):
    with single_lock(OUT/'controller.lock'):
        if stage=='freeze':
            print('frozen',freeze()['written'],flush=True);internal()
        elif stage=='predict':predict()
        else:raise ValueError('stage')
if __name__=='__main__':do(sys.argv[1])

