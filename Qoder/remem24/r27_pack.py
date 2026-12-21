"""Make a compact arithmetic replay from locked per-case decisions. No ID, text, original gold, user or device data exported."""
from pathlib import Path
import io,zipfile,json,sys,tempfile,subprocess
from r24d_audit import read,verified,load_labels,J,H,put
from r26_external import all_events,subset,ids,usercode
from r17_prepare import mk_zip
R=Path('runs')

def build():
    panels={};summaries={};proof={}
    def add(name,trial,which,candidate,arms,seed,stats,vs,count):
        unique=sorted({u for u,row in trial});keys={k:i for i,k in enumerate(unique)}
        observations=[[keys[u]]+[int(row[k])for k in which] for u,row in trial];assert len(observations)==count
        panels[name]=dict(candidate=candidate,arms=which,trials=observations,comparisons=arms,seed=seed)
        ref={}
        for arm in arms:
            c=vs[arm];ref[arm]=dict(gain=c.get('gain',c.get('delta')),interval=c.get('sim95',c.get('interval')),better=c.get('better',c.get('new_correct',c.get('wins',c.get('rescue')))),worse=c.get('worse',c.get('new_wrong',c.get('losses',c.get('harm')))))
        summaries[name]=dict(people=len(unique),questions=count,correct=stats,vs=ref)
    d=R/'R24d';pr=verified(d/'out');meta=read(d/'out/metrics.json');idx,long,labels=load_labels()
    for name in ['short','long']:
        doc=meta[name];tags=list(doc['stats']);keys=sorted(long if name=='long' else labels);events=[]
        for k in keys:
            links=idx[k];row={tag:pr[links[tag] if tag.startswith('full_')else links[tag]['id']]==labels[k]['label']for tag in tags};events.append((labels[k]['person'],row))
        add('R24d_'+name,events,tags,'full_all' if name=='long' else 'revision',list(doc['vs']),2424 if name=='long' else 2323,{a:v['correct']for a,v in doc['stats'].items()},doc['vs'],doc['questions'])
    d=R/'R25';t=read(d/'held/trace.json');pred=pr|read(d/'out/new.json');doc=read(d/'out/metrics.json');events=[];tags=list(doc['stats'])
    for k,v in sorted(labels.items()):
        if not v['updated']:continue
        links=t[idx[k]['revision']['id']]['ids'];events.append((v['person'],{a:pred[idx[k]['none']['id'] if a=='none' else links[a]]==v['label']for a in tags}))
    add('R25_withdrawal',events,tags,'withhold',list(doc['withdrawals']),2525,{a:v['forget']for a,v in doc['stats'].items()},doc['withdrawals'],doc['forget_n'])
    d=R/'R26';doc=read(d/'metrics.json');records=read(d/'decisions.json');data,_=subset();tags=list(doc['delayed']);hist=all_events();events=[]
    for r in data:
        if r['pref_type']!='ask_to_forget':continue
        u=usercode(r['persona_id']);arr=hist[u];orig,cmd=[z['content'] for z in json.loads(r['related_conversation_snippet'])if z['role']=='user']
        i,j=[next(a for a,txt,reply in arr if txt==s) for s in [orig,cmd]];dec=records[u][str(j)];answer=dict(dec['choice'])
        if str(i) not in dec['last_if_delayed']:continue
        answer['last']=dec['last_if_delayed'][str(i)];events.append((u,{a:r0==i for a,r0 in answer.items()}))
    add('R26_reference',events,tags,'pair',list(doc['comparisons']),2626,{a:v['correct']for a,v in doc['delayed'].items()},doc['comparisons'],69)
    d=R/'R27';doc=read(d/'local2/metrics.json');gold=read(d/'held/labels.json');index=read(d/'held/index.json');out=read(d/'local2/results.json');events=[];tags=list(doc['scores'])
    for k,z in sorted(gold.items()):
        if z['category']!='ask_to_forget':continue
        events.append((z['person'],{arm:out[index[k][arm]['key']]==z['answer']for arm in tags}))
    add('R27_withdrawal',events,tags,'pair',list(doc['vs']),2727,{a:v['withdrawal']for a,v in doc['scores'].items()},doc['vs'],74)
    for k in ['R24d/out','R25/out','R26','R27/local2']:
        for f in ['metrics.json','seal.json']:
            path=R/k/f;proof[k+'/'+f]=H(path.read_bytes())
    summary=dict(panels=summaries,observations_sha256=H(J(panels)),hashes=proof,dataset='PersonaMem-v2, Bowen Jiang et al., CC BY 4.0. Text-only validation, https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/tree/ed956dea41521fc4499acbc63f966e0fd3c053ba',
        scope='Arithmetic replay only. Run python replay.py with NumPy after extraction. Within each panel, first integer is a local cluster, subsequent integers flag correctness in the stated arm order. In R26 the target is a reference in a reordered history, not MCQ accuracy. No test or leaderboard claims. Panels overlap and must not be pooled.')
    files={'observations.json':J(panels),'summary.json':J(summary),'replay.py':Path('r24_to_27_replay.py').read_bytes()}
    data=mk_zip(files)
    with tempfile.TemporaryDirectory(dir=R)as path:
        with zipfile.ZipFile(io.BytesIO(data))as f:f.extractall(path)
        p=subprocess.run([sys.executable,'-I','-X','utf8','replay.py'],capture_output=True,cwd=path,encoding='utf8');assert p.returncode==0,(p.stderr,p.stdout)
        print(p.stdout)
    put(R/'R24-R27-replay.zip',data);print('verified',len(data),H(data))
if __name__=='__main__':build()
