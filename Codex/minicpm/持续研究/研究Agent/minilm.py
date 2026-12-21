"""Reproduce pinned MiniLM baseline without handing the research process answer files."""
from agent.common import *
set_local(2)
import argparse,shutil,subprocess,tempfile
def produce(model,split,tracks):
    low_priority()
    pin=read(ST.parent/'pinned.json')
    allow={r['path'][8:]:r['hash'] for r in pin['files'] if r['path'].startswith('release/')}
    if split=='test' and not (OUT/'freeze'/'policy.json').exists():raise RuntimeError('Freeze before any test predictions')
    out=OUT/'minilm'/split;out.mkdir(exist_ok=True,parents=True)
    model=Path(model).resolve()
    info=dict(model='sentence-transformers/all-MiniLM-L6-v2',weights=sha(model/'model.safetensors'),command='baseline.py --model LOCAL --config TRACK --split SPLIT',split=split,source=sha(ST/'baseline.py'))
    save(out/'inputs.json',info)
    for track in tracks:
        with tempfile.TemporaryDirectory(dir=OUT) as d:
            w=Path(d);name=f'{track}_{split}'
            files=['baseline.py',f'statements_{name}.jsonl',f'queries_{name}.jsonl']
            for k in files:
                if sha(ST/k)!=allow[k]:raise ValueError(k)
                shutil.copyfile(ST/k,w/k)
            env={**os.environ,'CUDA_VISIBLE_DEVICES':'','PYTHONUTF8':'1'}
            a=time.perf_counter()
            proc=subprocess.run([sys.executable,'-B','baseline.py','--config',track,'--split',split,'--model',str(model)],cwd=w,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            if proc.returncode:raise RuntimeError(proc.stdout.decode('utf8','replace')[-1300:])
            for arm in ['time_rerank','cosine']:
                f=w/f'sub_{name}_{arm}.jsonl';rs=rows(f)
                assert len(rs)==len(rows(w/files[2])) and all(len(r['ranking'])==20 for r in rs)
                atomic(out/f'{track}__{arm}.jsonl',f.read_bytes())
            print(now(),split,track,len(rs),round(time.perf_counter()-a,2),flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('model');ap.add_argument('split',choices=['val','test']);ap.add_argument('tracks',nargs='*')
    a=ap.parse_args();produce(a.model,a.split,a.tracks or ['full_corpus_anchor_free','anchor_free','anchor_free_natural_fallback','anchor_free_natural','anchored'])

