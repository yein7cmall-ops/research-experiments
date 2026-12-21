"""One-time guarded provisioning of B's exact existing weights. No Flash operations."""
from pathlib import Path
import json,sys,hashlib,os
D=Path(__file__).resolve().parent
B=D.parents[1]/'Agent-B'
sys.path.insert(0,str(B))
from nvlink import need,connect
p=json.loads((D/'live_before.json').read_bytes())
state=(B/'state.json').read_bytes();s=json.loads(state)
need(hashlib.sha256(state).hexdigest()==p['state_sha256'] and p['state_matches'],'state has changed')
mode=sys.argv[1];need(mode in ('inspect','seed','verify','exercise'),'mode')
expected=p['matrix']
with connect('COM13') as h:
    a=h.status();print('EEPROM',a,flush=True);need(not a['locked'],'nonempty unrelated EEPROM; no writes')
    if mode=='inspect':
        need(a==h.status(True),'inconsistent boot status');print('two scans agree');sys.exit(0)
    if mode=='seed':
        need(a['blank']==3 and a['generation']==0 and not a['valid'] and a==h.status(True),'not blank; do not initialize')
        cards=json.loads((B/'memory.json').read_bytes())['记忆']+list(s['notes'].values())
        flags=[sum(1<<i for i in set(r['线索'])) for r in cards if r['id'] not in s['hidden']]+s['history']
        h.request(10,0xb20a)
        for v in flags:h.request(8,v)
        need(h.weights()==expected,'staged migration differs; no EEPROM write')
        h.request(9,0xb29a);a=h.status();need(a['generation']==1 and a['good']==1,'initial commit failure')
    need(a['valid'] and h.weights()==expected,'live matrix differs')
    details=[]
    if mode=='exercise':
        # Restore the starting matrix exactly. The two update operations must target different slots.
        i,j=next((i,j) for i in range(16) for j in range(i+1,16) if expected[i][j]==0)
        for op in (2,3):
            before=h.status();h.request(op,(1<<i)|(1<<j));new=h.status();need(new['generation']==before['generation']+1 and new['active']!=before['active'],'slot rollover')
            target=[r[:] for r in expected];target[i][j]=target[j][i]=int(op==2)
            need(h.weights()==target,'update drift');need(new==h.status(True) and h.weights()==target,'recovery drift')
            details.append(dict(i=i,j=j,weight=target[i][j],status=new,restored=True))
            print('restored verified',details[-1],flush=True)
    now=h.status();need(h.status(True)==now and h.weights()==expected,'not equal after reload')
    need(h.status()==now,'read-only changed generation')
    result={'mode':mode,'source':'TWP2 COM13','all_directed_weights_match':240,'nonzero':sum(v>0 for x in expected for v in x),'status':now,'exercise':details}
    print(result);dest=D/(mode+'_'+str(now['generation'])+'.json')
    if not dest.exists():
        with dest.open('x') as f:json.dump(result,f,indent=2)
