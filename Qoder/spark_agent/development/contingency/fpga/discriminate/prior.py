from pathlib import Path
import time,sys,hashlib,json
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent));import wire_audit as a
start=time.perf_counter();p=D.parent/'physical';s=(D.parent/'stimuli.bin').read_bytes();raw=p/'wire.bin';arms=['normal','flat','noGoal']
assert a.sha(raw.read_bytes())=='96ef6fe7482589a60b15083890b074cc71fe66a61f3cfd1ac4b357fc88ed7f23'
assert a.sha(s)=='ef157b1b5c0e8fdde0bc0fb0f7cab44d03df0142c590c0e885612f0e4899da54'
rows=[]
with raw.open('rb') as f:
 r=a.FrameReader(f);[r.read(b'') for _ in range(3)]
 for seed in a.seeds[:21]:
  row=a.per_seed(r,seed,s);live=s[(seed-811001 if seed<821001 else 128)*52734]>>3&3
  b=(p/f'{seed}.bin').read_bytes();rec={'seed':seed};tr=[]
  for j,name in enumerate(arms):
   x=b[j*12288:j*12288+3072:6];late=[u&3 for u in x[-128:]];tr.append(late);rec[name]=late.count(live);rec[name+'_goals']=sum(u>>6==1 and u&3==live for u in x);rec[name+'_late_goals']=sum(u>>6==1 for u in x[-128:]);assert rec[name]==row['tail']['main' if j==0 else name][3]*128
  rec['port_diffs']=sum(a!=b for a,b in zip(tr[0],tr[2]));rows.append(rec)
 assert not f.read(1)
z={k:sum(x[k] for x in rows) for k in rows[0] if k!='seed'};z.update(denominator=len(rows)*128,same=sum(x['normal']==x['noGoal'] for x in rows),identical=sum(x['port_diffs']==0 for x in rows),frames=r.n)
print(z);out=dict(summary=z,rows=rows,wire=a.sha(raw.read_bytes()),seconds=time.perf_counter()-start);print(out['seconds'])
with (D/'prior_result.json').open('x',encoding='utf8') as f:json.dump(out,f,indent=1)
