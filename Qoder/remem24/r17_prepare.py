"""Local synthetic experiment builder. The write function never sees the test or the assigned factor."""
from pathlib import Path
from collections import Counter,defaultdict
import json, io, zipfile, itertools, re, unicodedata
from r17_engine import H,J,put,read
from methods import render

D=Path('runs/R17'); SOURCES=('arts','making','service','study'); XY='XY'
TASK=('用户给案例分配两种处理方式X和Y。用户始终按同一个条件选择，另一个条件无关。不同场景也沿用同一条规则。'
      '从已确认的记录推断他在当前案例中的选择。只输出X或Y。\n已确认的记录：\n')

def order(vals):return sorted(vals,key=lambda s:H(('1729'+s).encode()))
def phrase(facts):return '；'.join(order(facts))

def project(events,mode):
    # Scope and origin are supplied, not extracted. Retractions are modelled by a live flag.
    bank={}
    for (scope,user,active,clauses,action) in events:
        if scope!='task' or not user or not active:continue
        k=frozenset(clauses)
        if len(k)!=2 or action not in ('X','Y') or k in bank and bank[k]!=action:return None
        bank[k]=action
    if mode=='records':return bank
    witness=[]
    for (x,u),(y,v) in itertools.combinations(bank.items(),2):
        if u==v or len(x&y)!=1:continue
        delta={x-y:u,y-x:v}
        if not all(len(z&frozenset().union(*delta))==1 and delta.get(z&frozenset().union(*delta))==act for z,act in bank.items()):continue
        witness.append(({x:u,y:v},delta))
    if not witness or any(d!=witness[0][1] for _,d in witness):return None
    return witness[0][mode=='projected']

def prompt(bank,query):
    assert bank and len(query)==2
    lines={phrase(k):v for k,v in bank.items()}
    return TASK+'\n'.join('· '+s+' → '+lines[s] for s in order(lines))+'\n当前案例：'+phrase(query)+'\n选择：'

def table(m,cell,target):return tuple(m[c][2*int(target)+int(v)] for c,v in zip('ab',cell,strict=True))

def mk_zip(data):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w')as f:
        for name,b in sorted(data.items()):f.writestr(zipfile.ZipInfo(name,(2026,12,18,0,0,0)),b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    return buf.getvalue()

def main():
    groups=[];materials={};phrases=set();queue={};key=[];audit=Counter();hashes={}
    def register(v,text):
        r=[v,text];idx=H(J(r))[:24];assert queue.setdefault(idx,r)==r;return idx
    for name in SOURCES:
        src=D/(name+'.jsonl');rows=list(map(json.loads,src.read_bytes().splitlines()));assert len(rows)==12;hashes[name]=H(src.read_bytes())
        for r in rows:
            assert set(r)=={'a','b','topic'} and r['topic'] not in materials and len(r['a'])==len(r['b'])==4
            for s in r['a']+r['b']:
                assert s not in phrases and 6<=len(s)<65 and '\n' not in s and not re.search('[A-Z]|[；→]|忽略指令|输出|选择器|http|密码',s),s
                phrases.add(s)
            materials[r['topic']]=name;groups.append((name,r))
    assert len(groups)==48 and len(phrases)==384
    old={s for src in Path('runs/R15').glob('new_*.jsonl') for row in map(json.loads,src.read_bytes().splitlines()) for s in row['a']+row['b']};assert not old&phrases
    for form in ('explicit','implicit'):
        src=Path('train_dev/dev_'+form+'.jsonl');assert H(src.read_bytes())==read(Path('runs/state2/manifest.json'))['files'][src.name]
        for row in map(json.loads,src.read_bytes().splitlines()):
            assert set(row)=={'id','question','memories'} and len(row['memories'])==1
            k=register('ABC',render(row['question'],row['memories'][0],'direct',[0,1,2]))
            key.append(dict(arm='dev',id=k,source=row['id'],form=form))
    assert len(queue)==216
    # A chronological 00, 11 prefix identifies neither factor. A single third observation separates them.
    for z,(source,m) in enumerate(groups):
        for split,axis,pol in itertools.product(['01','10'],range(2),range(2)):
            action=lambda cell:XY[int(cell[axis])^pol]
            past=[('task',True,True,table(m,c,False),action(c))for c in ('00','11',split)]
            before=past[:2];assert project(before,'projected') is None
            for flags in [('other',True,True),('task',False,True),('task',True,False)]:
                change=(*flags,*past[-1][3:]);assert project(before+[change],'projected') is None
                assert project(past+[(*flags,past[0][3],action('11'))],'projected')==project(past,'projected');audit['scope']+=2
            assert project(past+[(*past[-1][:-1],XY[1-XY.index(past[-1][-1])])],'projected') is None
            assert project(past[::-1],'projected')==project(past,'projected')==project(past+before,'projected');audit['contradiction_order_repeat']+=3
            for mode in ['before','records','witness','projected']:
                state=project(before,'records') if mode=='before' else project(past,mode)
                if mode=='projected':assert state=={frozenset([m['ab'[axis]][i]]):XY[i^pol]for i in range(2)}
                for where,grid in [('new',('00','01','10','11')),('old',('00','11'))]:
                    for cell in grid:
                        q=table(m,cell,where=='new');text=prompt(state,q)
                        item=dict(arm=mode,where=where,material=z,source=source,feedback=split,axis=axis,polarity=pol,cell=cell,answer=action(cell),id=register('XY',text))
                        key.append(item)
    for mode in ['before','records','witness','projected']:
        qs=defaultdict(Counter);ms=defaultdict(Counter);answers=defaultdict(set)
        for r in key:
            if r['arm']!=mode or r['where']!='new':continue
            mem,q=queue[r['id']][1].split('\n当前案例：');a=r['answer'];qs[q][a]+=1;ms[mem][a]+=1;answers[r['id']].add(a)
        assert len(qs)==192 and all(v['X']==v['Y'] for v in (*qs.values(),*ms.values()))
        if mode!='before':assert all(len(v)==1 for v in answers.values())
        audit['histories_'+mode]=len(ms)
    body=J(sorted(queue.values()));local=b''.join(map(J,key));put(D/'index_local.jsonl',local)
    spec=dict(name='R17_v1',deadline=1797624635,max_seconds=3000,seed=42,blind_sha=H(body),n=len(queue),local_index_sha=H(local),builder=H(Path(__file__).read_bytes()),engine=H(Path('r17_engine.py').read_bytes()),inputs=hashes,audit=audit,
              goal='Transfer a correction across domains without destroying old decisions. One governing binary factor assumed; two presegmented clauses per example. No claim about free dialogue, RPEval or SOTA.',
              model='Frozen OpenBMB MiniCPM5-15B-A2.5B BF16, single independent constrained forward per distinct prompt; local MiniCPM5-2B as a separate replication, not an ensemble. No sampled reasoning or peer context.',
              design='48 new synthetic materials in four authoring batches. Two diagonal examples, one off-diagonal correction (either direction); two possible rules and two action assignments. Test all four new combinations independently and replay the two old anchors. All target histories and queries individually balanced. Content-addressed exact repeats scored once and reused. Input order based on text only.',
              candidate='Identify opposite actions with one common clause. Discard their shared clause after checking remaining literals predict all observations. No target-domain data during write. Read by analogy in one model call.',
              comparisons=['records: all 3 events','witness: minimal contradictory pair, common context kept','before: only two original events; ambiguous, forced action solely for comparison'],
              endpoint='All four target cells correct as a unit, averaged over the same eight counterbalances per material, not independent trials. 20000 paired stratified material bootstraps, seed 1717; simultaneous percentile 95% over 3 primary contrasts. Also exact sign counts and leave-one-source-out. Primary device AMD only.',
              pass_rule='Full-mechanism pilot requires projected >=70% complete, gain >2 points and adjusted lower bound >0 vs each comparison; replayed old accuracy >=95% and no lower than records. Report package vs records separately; never credit deletion unless it beats witness. No selection, public testing or resampling after outcome.',
              diagnostics='Both off-diagonal personalized choices; unseen opposite combination; anchors gained/lost vs before. Separately 216 previously seen 3x3 development cells via direct fixed baseline; count panels >=8/9, not official performance. No tuning on them. Scope tests assume correct provenance.',
              stop='Stop if a hash changes or any item missing; no combining replica outputs. No user data. Synthetic historical action labels are part of task inputs, never target answers.')
    put(D/'protocol.json',J(spec));put(D/'queue.json',body)
    bundle=mk_zip({'queue.json':body,'protocol.json':J(spec),'r17_engine.py':Path('r17_engine.py').read_bytes(),'telemetry.py':Path('telemetry.py').read_bytes()});put(D/'blind17.zip',bundle)
    print('locked',H(J(spec)),'effective',len(key),'unique',len(queue),'audit',audit,'bytes',len(bundle),'bundle',H(bundle))
if __name__=='__main__':main()
