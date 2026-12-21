"""Re-fit the CPU studies and regenerate the synthetic cache traces in an isolated lab."""
from .common import *
import shutil,subprocess
def child():
    from .challenges import install
    from .inbox import cycle
    from .watch import explore,snapshot
    from .recheck import cpu
    low_priority();install(ROOT/'inbox')
    end=time.time()+3600
    result=cycle(OUT,end,default=True,max_new=28)
    if result!='waiting_for_new_data':raise RuntimeError(result)
    if explore(ROOT/'reports',end)!='complete':raise RuntimeError('incomplete exploration')
    snapshot(ROOT/'reports')
    print('Independent CPU trials',cpu())
def replicate():
    if not __debug__:raise RuntimeError('assertions required')
    if (OUT/'STOP').exists():raise RuntimeError('stop requested')
    low_priority()
    replay=ROOT/'replays'/(dt.datetime.now(JST).strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    replay.mkdir(parents=True,exist_ok=False)
    started=time.monotonic()
    scripts=[ROOT/'lab.py',*ROOT.glob('*.md'),*(ROOT/'agent').glob('*.py')]
    scope=OUT/'scope'
    data=[*(SOURCE/'scope').rglob('*.json*'),scope/'lock.json',scope/'study_complete.json']
    for part in ('calibration','development','transfer','regression'):
        data.extend([scope/part/k for k in ['parsed.jsonl','responses.jsonl.gz','settings.json','complete.json']])
    for p in scripts+data:
        dest=replay/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    print('Fresh workspace',replay.name,flush=True)
    env={**os.environ,'LAB_REPORT_DIR':'','PYTHONUTF8':'1'}
    with (replay/'cpu.log').open('wb') as f:
        job=subprocess.Popen([sys.executable,'-B','-u','-m','agent.replicate','child'],cwd=replay,env=env,stdout=f,stderr=subprocess.STDOUT)
        while job.poll() is None:
            if (OUT/'STOP').exists() and not (replay/'workspace/STOP').exists():atomic(replay/'workspace/STOP','stop\n')
            try:job.wait(timeout=1)
            except subprocess.TimeoutExpired:continue
    if job.returncode:raise RuntimeError('fresh run stopped, see replays/'+replay.name+'/cpu.log')
    new=replay/'workspace';matches={};result=[]
    from .challenges import suite
    from .learn import old_rows,validate_sets,schema
    for d,a in [old_rows(),*[[[schema(x) for x in data] for data in suite(i).values()] for i in (1,2)]]:
        tr,sel=validate_sets(d,a);code=digest(dict(train=tr,compare=sel,audit=a))[:16]
        initial=OUT/'renewal'/code;second=new/'renewal'/code
        for name in ['audit_predictions.jsonl','result.json']:
            if sha(initial/name)!=sha(second/name):raise ValueError('retraining differs for '+code+'/'+name)
        for key in ['selected','config','first','n','reason']:
            assert read(initial/'frozen.json')[key]==read(second/'frozen.json')[key]
        matches[code]=dict(n=read(second/'frozen.json')['n'],pred=sha(second/'audit_predictions.jsonl'),metrics=sha(second/'result.json'))
    assert read(OUT/'capacity/traces.json')==read(new/'capacity/traces.json')
    assert read(OUT/'capacity/selected.json')['winner']==read(new/'capacity/selected.json')['winner']
    for folder in sorted((OUT/'frontier').glob('wave-*')):
        other=new/'frontier'/folder.name
        a,b=(read(h/'complete.json') for h in (folder,other))
        assert all(a[k]==b[k] for k in ('choice','first','next','stats','paired'))
        assert sha(folder/'development.jsonl')==sha(other/'development.jsonl')
        result.append(dict(wave=a['wave'],passed=a['stats']['retain'],evaluation=a['paired']))
    assert len(result)==read(new/'frontier/complete.json')['waves']
    summary=dict(completed=now(),refit_seconds=round(time.monotonic()-started,3),batches=matches,
            cached_traces=sha(new/'capacity/traces.json'),automatic=result,from_sealed_reader_outputs=True)
    save(replay/'replication.json',summary);print(json.dumps(summary,ensure_ascii=False),flush=True)
    return summary
if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='child':child()
    else:replicate()
