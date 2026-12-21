"""Run `python replay22.py` in an extracted copy, Python 3.12 + NumPy 2.4.4. No inference or network.
--bundle is only used in the original research directory. Metrics are regenerated and compared with the sealed originals.
"""
import os,sys,hashlib,json,zipfile,io
from pathlib import Path
root=Path(__file__).resolve().parent
os.chdir(root)

def sha(b):return hashlib.sha256(b).hexdigest()

def bundle():
    source=[Path(k+'.py')for k in ['replay22','r21_feedback','r21_reader','r21_score','r22_rules','r22_recheck','r22_ground','r22_score','r20_scope','r17_prepare','r17_engine','methods','telemetry']]
    papers=[Path('runs/R21-R22-stage.pdf')];source+=[Path('runs/R18',k+'.jsonl')for k in ('north','east','south','west')]
    for run in ['R21','R22']:
        d=Path('runs')/run
        source+=[p for p in d.glob('*')if p.is_file() and p.suffix in ('.py','.json','.jsonl') and not p.name.startswith('amd_final')]
        for dev in ['amd15','local2']:
            if (d/dev).exists():source+=[d/dev/f for f in ['lock.json','results.json','seal.json','gpu.jsonl','metrics.json']]
    payload={p.as_posix():p.read_bytes()for p in source+papers};assert len(payload)==len(source)+1 and all('private/' not in p for p in payload)
    content=json.dumps({k:sha(v)for k,v in sorted(payload.items())},indent=2,sort_keys=True).encode();payload['sha256.json']=content
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w')as z:
        for k,v in sorted(payload.items()):z.writestr(zipfile.ZipInfo(k,(2026,12,18,0,0,0)),v,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    path=Path('runs/R21-R22-replay.zip')
    with path.open('xb')as f:f.write(b.getvalue())
    print('archive',len(payload),len(b.getvalue()),sha(b.getvalue()))

def replay():
    if not __debug__:raise RuntimeError('verification requires standard Python, not -O')
    if Path('sha256.json').is_file():
        expected=json.loads(Path('sha256.json').read_bytes())
        for k,h in expected.items():assert sha(Path(k).read_bytes())==h,k
        print('verified',len(expected),'file digests')
    import r21_score,r22_rules,r22_recheck,r22_score
    r21_score.score('amd15');r21_score.score('local2');r22_rules.main();r22_recheck.main();r22_score.main()
    print('PASS: matched existing scores and counterexamples. No new model calls.')

if __name__=='__main__':
    if '--bundle' in sys.argv:bundle()
    else:replay()
