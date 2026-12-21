"""External diagnostic, publicly released synthetic text-only PersonaMem v2, validation split only.
No benchmark/test rows, no real user data and no use of the oracle metadata for blind inputs.
"""
import ast, json, csv, io, random, re, hashlib, sys, time
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import urllib.request, urllib.error

D=Path('runs/R23');REV='ed956dea41521fc4499acbc63f966e0fd3c053ba';BASE='https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/resolve/'+REV+'/'
RAW='a47a7dd3879de5e282c6d15266437ed44cf69c0c93c79634645dbd73d655b29a';DEADLINE=1797624635

def h(b):return hashlib.sha256(b).hexdigest()
def J(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode()
def read(p):return json.loads(p.read_bytes())
def put(p,b):
    if p.exists():
        if p.read_bytes()!=b:raise ValueError(str(p))
    else:
        t=p.with_suffix('.part');t.write_bytes(b);t.replace(p)

def usercode(pid):return h(('pm23person:'+str(pid)).encode())[:16]
def ids(row):return h(('pm23item:'+row['persona_id']+'\0'+row['user_query']).encode())[:24]

def load_history(entry):
    path,pid=entry;file=D/'hist'/(pid+'.json');assert re.fullmatch(r'data/chat_history_32k/[A-Za-z0-9_-]+\.json',path)
    if time.time()>=DEADLINE-150:raise TimeoutError('study deadline')
    if file.exists():return pid,h(file.read_bytes())
    try:
        req=urllib.request.Request(BASE+path,headers={'User-Agent':'remem24-validation/1.0'})
        with urllib.request.urlopen(req,timeout=40) as r:
            if r.status!=200:raise ValueError('HTTP '+str(r.status))
            b=r.read(2**22);assert len(b)<2**22
    except urllib.error.HTTPError as e:
        if e.code in (401,403,429):raise PermissionError(str(e.code)) from None
        return pid,{'status':e.code}
    except (TimeoutError,urllib.error.URLError):return pid,{'status':'network'}
    doc=json.loads(b);assert 'chat_history'in doc
    history=[]
    for msg in doc['chat_history']:
        if msg['role']=='system':continue
        assert msg['role']in ('user','assistant') and isinstance(msg['content'],str)
        history.append([msg['role'],msg['content']])
    assert history
    body=J(dict(source=h(b),messages=history));put(file,body);return pid,h(body)

def main():
    val=D/'held/val.csv';assert h(val.read_bytes())==RAW
    rows=list(csv.DictReader(io.StringIO(val.read_bytes().decode())));assert len(rows)==2061 and len({ids(z) for z in rows})==2061
    # No stratification on answer, topic, deletion or update status. No cherry-picking by availability.
    people=sorted({usercode(row['persona_id'])for row in rows});assert len(people)==735
    selected=people[:96];subset=[row for row in rows if usercode(row['persona_id'])in selected]
    requests={};questions=[];gold={}
    for row in subset:
        idx=ids(row);p=usercode(row['persona_id']);url=row['chat_history_32k_link'];assert requests.setdefault(p,url)==url
        raw=ast.literal_eval(row['user_query']);assert raw['role']=='user'and isinstance(raw['content'],str)
        choices=[row['correct_answer'],*json.loads(row['incorrect_answers'])];assert len(set(choices))==4
        rng=random.Random(int(h(('pm23shuffle:'+idx).encode()),16));rng.shuffle(choices)
        questions.append(dict(id=idx,person=p,query=raw['content'],choices=choices))
        gold[idx]=dict(label='ABCD'[choices.index(row['correct_answer'])],person=p,updated=row['updated']=='True',group=row['pref_type'])
    assert len(requests)==96 and len(set(requests.values()))==96
    body=J(sorted(questions,key=lambda x:x['id']));put(D/'queries.json',body);put(D/'held/key.json',J(gold))
    cfg=dict(source='Bowen Jiang et al., PersonaMem-v2, CC BY 4.0. Public synthetic validation subset of text histories 32k. Not official benchmark split.',url=BASE+'benchmark/text/val.csv',source_sha=RAW,script=h(Path(__file__).read_bytes()),rows=len(rows),persons=len(people),sampled=selected,sample_n=len(gold),query_hash=h(body),seed='lexicographic first 96 sha256 IDs; independent SHA-256 candidate shuffle per ID; not process-randomized Python hash',versions='Pinned validation CSV has 2061 rows vs 2600 mentioned on dataset card; use actual file. No raw profile, oracle memory, split metadata, preference, evidence snippet or label in prompts. Original system message omitted.')
    put(D/'dataset.json',J(cfg));print('SUBSET',len(gold),len(requests),cfg['query_hash'],flush=True)
    t=time.monotonic();seen={};errors={}
    with ThreadPoolExecutor(3)as pool:
        for i in range(0,len(selected),12):
            for pid,status in pool.map(load_history,[(requests[z],z)for z in selected[i:i+12]]):
                if isinstance(status,str):seen[pid]=status
                else:errors[pid]=status
            print('signed data',len(seen),'missing',len(errors),'s',round(time.monotonic()-t,1),flush=True)
    if errors:raise RuntimeError(str(errors))
    assert set(seen)==set(selected);put(D/'histories.json',J(seen));print('READY',len(selected),len(gold),h(J(seen)))
if __name__=='__main__':main()
