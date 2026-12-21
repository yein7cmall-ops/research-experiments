"""Old exam: run only unlabelled requests. A live rerun is paired with the frozen product and a relation oracle."""
from pathlib import Path
import hashlib,json,sys,os,collections,math,time,copy,re,cProfile,profile
here=Path(__file__).resolve().parent;work=here.parent
project=(work/'../../../2026-12-12/mimoai-v3-20-agent-12-28').resolve()
sys.path.insert(0,str(work.parent/'outputs/拾忆2B'))
sys.path.insert(0,str(work))
from memory2b import MiniCPM,Memory,normalize,decide,assess
from memory2b.risk import name_match,normal
from memory2b.existing import prepare_schedule,propose_schedule
from memory2b.local import prompt
from run_diagnostic import run_one
from lab import low_priority,single_lock,P
from better_reader import number_rule
import value as parser
def get(p):return json.loads(p.read_text('utf8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stable(p,d):
    raw=json.dumps(d,ensure_ascii=False,indent=2,sort_keys=True).encode()
    if p.exists():assert p.read_bytes()==raw,p
    else:p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(raw)
    return sha(p)
def key(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def build_inputs():
    rows=get(work/'probe_input.json')
    assert sha(work/'probe_input.json')==get(work/'round15/plan.json')['config']['requests']
    for row in rows:
        # The original exam supplies schedule vs plain-task metadata; use that exact task flag.
        row['form']='pair' if 'alias' in row else 'fields' if row['case'][0] in 'DF' else 'simple'
    return rows
def as_action(a,slot):
    return dict(action=a,target=slot if a=='WRITE' else None,values={})
def pair_data(x):
    names=x['alias'];h=x['h']
    hits=[(i,n) for i,g in enumerate(names) for n in g if name_match(normal(n)).match(normal(h))]
    if len(hits)!=1:return None
    i,target=hits[0];other=names[1-i][0 if x['lang']=='zh' else -1]
    chunks=re.split(r'(?<=[;；])\s*',x['e'])
    if len(chunks)!=2:return None
    return dict(target=target,other=other,lang=x['lang'],claim=x['h'],sentences=chunks,aliases=[names[i],names[1-i]])
def run():
    low_priority();rows=build_inputs()
    code=work.parent/'outputs/拾忆2B/memory2b'
    hashes={f.name:sha(f) for f in code.glob('*') if f.is_file()}
    lock=stable(here/'old_lock.json',dict(source=sha(work/'probe_input.json'),program=hashes,parser=sha(work/'run_diagnostic.py'),driver=sha(Path(__file__)),protocol=sha(here/'protocol.json')))
    net=MiniCPM();cache={};details={};calls=0
    def reader(q):
        nonlocal calls
        k=key(prompt(q));calls+=1
        if k not in cache:
            path=here/'replay_cache'/f'{k}.json'
            if not path.exists():
                out=net(q)
                stable(path,dict(tag=lock,request=q,read=out));time.sleep(.025)
            data=get(path);assert data['tag']==lock and key(prompt(data['request']))==k
            cache[k]=data['read']
        return cache[k]
    def lookup(pair):
        rule=number_rule(pair['h'],pair['e'])
        if rule:return dict(relation=rule['relation'],allowed=True,tokens=0,method='decimal')
        # Target is not consumed by MiniCPM._tokens. Use a placeholder only for an unscoped relation.
        q=dict(claim=pair['h'],sentences=[pair['e']],target='(fact)',other='',lang=pair['lang'])
        r=reader(q);return dict(relation=dict(T='YES',F='NO',U='UNKNOWN')[r['tag']],allowed=r['gap']>=.10,tokens=r['tokens'],gap=r['gap'],scores=r['scores'],method='head')
    with single_lock(P/'gpu.lock'), Memory(':memory:',reader) as db:
        for j,row in enumerate(rows):
            uid=row['case'];db.set_permission(uid,True)
            out=run_one(row,'routed',lookup);reader_old=out['reader'] or {}
            bridge='existing';a=out['answer'];candidates=[];capable=[]
            for rel in ['YES','NO','UNKNOWN']:
                r=run_one(row,'routed',lambda p:dict(relation=rel,allowed=True,tokens=0))
                if r['answer'] not in candidates:candidates.append(r['answer'])
            tokens=reader_old.get('tokens',0);v={};active=None
            if row['form']=='pair':
                q=pair_data(row)
                if q:
                    for i,text in enumerate(q['sentences']):db.remember(uid,'source'+str(i),text)
                    active=db.from_memory(uid,row['target'],'checked',sources=['source0','source1'],target=q['target'],other=q['other'],
                        lang=q['lang'],claim=q['claim'],aliases=q['aliases'],separate_records=True,auto_commit=True,write_when='T' if row['rule'][0]=='WRITE' else 'F')
                    bridge='independent';applied=db.get(uid,row['target'])
                    a=as_action('WRITE' if applied else active['action'],row['target'])
            elif row['form']=='fields' and row.get('aliases'):
                active=propose_schedule(db,uid,row['lines'],row['aliases'],parser.parse,request_id=uid,auto_commit=True)
                bridge='schedule';slot=active.get('key');applied=db.get(uid,slot) if slot else None
                a=as_action('WRITE' if applied else active['action'],slot)
                if applied:a['values']=applied['value']
            if active:
                v=active.get('detail',{});tokens=v.get('tokens',0)
            details[uid]=dict(original=out,bridge=bridge,answer=a,tokens=tokens,verdict=v,candidates=candidates)
            if (j+1)%48==0:print(j+1,'tasks',len(cache),'distinct calls',flush=True)
    stable(here/'old_raw.json',dict(plan=lock,records=details,distinct=len(cache),calls=calls))
if __name__=='__main__':run()
