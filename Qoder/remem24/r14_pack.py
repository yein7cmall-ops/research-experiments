"""Build a portable, offline scoring and frozen-embedding replay package for R14."""
from pathlib import Path
from hashlib import sha256
from collections import Counter,defaultdict
import json,sys,subprocess,io,zipfile,tempfile
from contrast_run import D,ROOT,stable,manifest,materials,vectors,read,pack,check,sources


def inspect_poles(cases,vec,records):
    # Independent check: use author alignments AFTER sealing decisions. No fallback for the predictor.
    counts=defaultdict(list);swap=0
    for r in records:
        if r['domain']!='far':continue
        m=r['material'];axis=r['factor'];i=int(r['cell'][axis]);j=int(r['cell'][1-axis]);g=cases[m][1]
        relevant=g['axes'][axis];other=g['axes'][1-axis];u=vec[relevant['far'][i]];v=vec[other['far'][j]]
        a,b=[vec[x] for x in relevant['history']];c,d=[vec[x] for x in other['history']]
        swap+=int((u-v)@(a+b-c-d)<=0)
        pole=int(u@(b-a)>0);chosen=g['values'][pole^r['polarity']]
        check(chosen==r['outputs']['contrast'],'direct polarity reconstruction mismatch')
        counts[m,axis,i].append(pole)
    check(swap==0 and len(counts)==96 and all(len(items)==8 and len(set(items))==1 for items in counts.values()),'mapping not stable')
    by_factor=[]
    for m,(_,g) in enumerate(cases):
        for k,ax in enumerate(g['axes']):
            picked=[counts[m,k,i][0] for i in (0,1)]
            by_factor.append(dict(task=g['name'],axis=ax['name'],recovered_levels=picked,original_levels=[0,1],
                       pattern='preserved' if picked==[0,1] else ('reversed' if picked==[1,0] else 'collapsed')))
    return dict(description='Post-hoc description on supplied, separable clauses. Not a label for neural states or proof of model reasoning.',
                counts=dict(Counter(r['pattern']for r in by_factor)),unique_conditions=len(counts),repetitions=8,by_factor=by_factor)


def main():
    meta,lock=manifest();cases,texts=materials();vec=vectors(texts,lock);records=list(map(json.loads,(D/'predictions.jsonl').read_bytes().splitlines()))
    summary=inspect_poles(cases,vec,records);print('unique factor patterns',summary['counts']);stable(D/'directions.json',pack(summary))
    files={}
    for key in ('contrast_run.py','contrast_rule.py','contrast_eval.py','test_contrast.py','r14_audit.py'):
        files[key]=(ROOT/key).read_bytes()
    for file in (*sources().values(),D/'lock.json',D/'protocol.json',D/'gpu_seal.json',D/'pred_seal.json',D/'predictions.jsonl',D/'metrics.json',D/'audit.json',D/'posthoc.json',D/'directions.json',*sorted(D.glob('vectors_*.npz'))):
        files['runs/R14/'+file.name if file.parent==D else 'runs/'+file.name]=file.read_bytes()
    # Allowlist only the replay code; the packager itself is not a replay dependency.
    kit={'复核范围':'只重算缓存中的统计及冻结向量对应的操作，不再调用模型。24个合成情境，不是自然对话评测。',
         '标准库复算':'在解压目录执行 python -B -S r14_audit.py',
         '从向量重放':'在已安装 NumPy 的环境执行 python -B replay_vectors.py；不联网，无需 GPU。',
         '解释':'因素级结果看 runs/R14/directions.json；原始门槛看 protocol.json；所有重复组合均在情境内聚类。'}
    files['说明.json']=(json.dumps(kit,ensure_ascii=False,indent=2)+'\n').encode()
    files['replay_vectors.py']=(ROOT/'replay_vectors.py').read_bytes()
    files['checksums.json']=pack({k:sha256(v).hexdigest() for k,v in files.items()})
    for k,v in files.items():
        check(not k.startswith(('/','..')) and 'private/' not in k and not any(s in v for s in [b'AppData',b'private_key_hex',b'WorkBuddy']),'unsuitable package '+k)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for k,v in sorted(files.items()):z.writestr(zipfile.ZipInfo(k,(2026,12,18,0,0,0)),v,compress_type=zipfile.ZIP_DEFLATED)
    with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(buf) as z:
        check(z.testzip() is None,'corrupt');z.extractall(tmp)
        subprocess.run([sys.executable,'-B','-S','r14_audit.py'],cwd=tmp,check=True,stdout=subprocess.PIPE)
        subprocess.run([sys.executable,'-B','replay_vectors.py'],cwd=tmp,check=True)
    stable(D.parent/'R14-replay.zip',buf.getvalue());print('verified kit',len(buf.getvalue()),sha256(buf.getvalue()).hexdigest())

if __name__=='__main__':main()
