"""Export only typed, deidentified, directed edges and the offline verification code."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import io, json, subprocess, sys, tempfile


def encoded(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
def digest(x):return sha256(x).hexdigest()


def main():
    files={p:Path(p).read_bytes() for p in ['activation.py','dormancy.py','forks.py','fork_demo.py','justification.py','stategraph.py',
                                         'test_forks.py','test_justification.py','test_stategraph.py','verify_forks.py']}
    records=json.loads(Path('runs/delayed_effect.json').read_bytes());demo=json.loads(Path('runs/information_window.json').read_bytes())
    for report in (records,demo):
        for name,h in report['code'].items():
            if digest(files[name])!=h:raise ValueError('changed source '+name)
    topologies=[];missing=0
    for name in ('R09','R09shift'):
        raw=(Path('runs')/name/'trace.jsonl').read_bytes()
        if digest(raw)!=records['sets'][name]['source_sha256']:raise ValueError('archive changed')
        for line in raw.splitlines():
            log=json.loads(line).get('events')
            if not log:missing+=1;continue
            ids={e['id']:n for n,e in enumerate(log)};topology=[]
            for e in log:
                if e['op'] not in ('set','block','lift','retract','rollback'):raise ValueError('unexpected operator')
                topology.append([e['op'],ids[e['ref']] if 'ref' in e else None])
            topologies.append(topology)
    files['structures.json']=encoded(dict(no_graph=missing,graphs=sorted(topologies,key=encoded)))
    files['expected.json']=encoded(dict(law=records['independent_crosscheck'],separation=demo['separation'],
        usage='解压后在该目录运行 py -3.12 -B -S verify_forks.py 或 python -B -S verify_forks.py。仅检查结构与受限模型中的信息成本。没有题目、答案、权重或用户记录。'))
    files['checksums.json']=encoded({k:digest(v) for k,v in files.items()})
    payload=io.BytesIO()
    with ZipFile(payload,'w') as z:
        for k,v in sorted(files.items()):
            if not v or any(w in v for w in (b'AppData',b'private_key',b'WorkBuddy',b'private/',b'Users/')):raise ValueError(k)
            z.writestr(ZipInfo(k,(2026,12,18,0,0,0)),v,compress_type=ZIP_DEFLATED)
    with tempfile.TemporaryDirectory() as tmp,ZipFile(payload) as z:
        if z.testzip() is not None or sorted(z.namelist())!=sorted(files):raise ValueError('archive')
        z.extractall(tmp)
        subprocess.run([sys.executable,'-B','-S','verify_forks.py'],cwd=tmp,check=True)
    file=Path('runs/fork_kit.zip');data=payload.getvalue()
    if file.exists():
        if file.read_bytes()!=data:raise ValueError('file already exists')
    else:
        with file.open('xb') as f:f.write(data)
    print(file,len(data),digest(data))
if __name__=='__main__':main()
