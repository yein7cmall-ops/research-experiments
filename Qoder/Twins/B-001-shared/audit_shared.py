"""Read saved traces, never connect to a device. Offline reconstruction only."""
import sys,struct,hashlib,json,collections
from pathlib import Path
import schedule as S,build_life as build,evaluate as E
from schedule import need,sha,ROOT
from audit import identity,crc
D=build.D;P=D/'physical'
read=lambda p:json.loads(p.read_bytes())
def retain(path,item):
 if path.exists():need(read(path)==json.loads(json.dumps(item)),'different record '+str(path));return
 with path.open('x',encoding='utf8') as f:json.dump(item,f,ensure_ascii=False,indent=1)

def wire():
 r=read(P/'receipt.json');need(r['ok'] and r['restored'] and r['verified']==2151 and r['pages']==len(S.J) and r['pilotPassed'],'board failed or incomplete')
 need(r['runner']==sha(ROOT/'run_board.py') and r['build']==sha(D/'build_receipt.json'),'runner or build receipt drift')
 for f,h in r['files'].items():need(sha(P/f)==h,'physical evidence drift '+f)
 b=read(D/'build_receipt.json');need(sha(ROOT/'evaluate.py')==b['audit'] and b['sources']==build.check(),'source drift');build.verify_sources()
 new=read(P/'load.json');back=read(P/'recovered.json');old=back['receipt'];rel=D/('release_'+b['bit'][:10]);
 need(new['sbit']==b['bit']==sha(rel/'twin_b.sbit') and new['svf']==b['svf']==sha(rel/'growth.svf'),'image drift')
 need(old['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and all(x['id']==['0x603899']*3 and x['done'] and x['bytes']==9188552 for x in (new,old)),'part/restore receipt')
 before=read(P/'before.json')['frames'][1:];after=back['frames'][-2151:]
 need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)) and r['beforeSweeps']<=back['target']<=r['afterSweeps'],'old BGRW2 mismatch')
 out=bytearray();sn=None;last=0;committed=None;timeline=[];feedback=0;blind=0
 with (P/'wire.bin').open('rb') as f:
  for i in range(-3,len(S.J)+1):
   ts,end,n,k=struct.unpack('<QQHH',f.read(20));tx=f.read(n);rx=f.read(k);serial=E.get(tx[3:5])
   need(ts>=last and end>=ts and (sn is None or (sn+1)%65536==serial) and crc(tx) and crc(rx) and rx[:5]==b'CY'+tx[2:5],'wire CRC, serial or timestamp');last=end;sn=serial
   if i<0 or i==len(S.J):need(n==k==7 and tx[:3]==b'CX?','handshake');continue
   idx,c,op,p,pol,meta=S.J[i]
   need(n==568 and k==775 and tx[:3]==b'CX3' and tx[5:-2]==S.encode(op,p,pol,committed),'unexpected host input')
   body=rx[5:-2];out.extend(body)
   if op==S.SENSE:
    need(committed is None and not any(tx[17:-2]) and not pol,'outcome leakage');committed=body[0]&1
    if idx in (0,8) and meta[0] in ('test','train') and meta[1] in (0,1) and meta[2]=='normal':
     timeline.append(dict(index=i,serial=sn,world=idx,meta=meta,before=ts,reply=end,motor=committed,tx=tx[:17].hex(),header=body[:18].hex()))
   elif op in (S.RESULT,S.CANCEL):
    need(committed is not None,'late action');feedback+=op==S.RESULT;blind+=op==S.CANCEL
    if timeline and timeline[-1]['index']==i-1:timeline[-1].update(after=ts,response=tx[6] if op==S.RESULT else None)
    committed=None
   else:need(committed is None,'interrupted trial')
  need(not f.read(1),'extra traffic')
 need(bytes(out)==(P/'board.bin').read_bytes()==build.full_sim(),'actual/sim difference')
 return bytes(out),dict(frames=len(S.J)+4,feedback=feedback,withoutFeedback=blind,wireSHA=sha(P/'wire.bin'),restored=r['verified'],samples=timeline)

def review(raw,metrics):
 # For each pairing the two queries start from the same unmodified electrical
 # reset, random tape position and weights. Match active source lesion budgets.
 panels=[];tot=collections.Counter();nz=[];same=[];fingerprints=[];offset=0
 for ci,c in enumerate(S.CASES):
  h={};stats=collections.Counter();meta=[];state=None;start=None;row=metrics['rows'][ci]
  train={tuple([*e['x'],e['d']]) for e in c['train']}
  need(len(train)==8 and len(c['train'])==96 and not any(tuple([*e['x'],e['d']]) in train for e in c['test']+c['fresh']),'test overlap')
  for key in ['test','position','fresh']:
   for a,b in zip(c[key][0::2],c[key][1::2]):need(a['x'][:2]==b['x'][:2][::-1] and a['x'][2:]==b['x'][2:] and a['d']==b['d'] and a['side']==b['side'] and a['polarity']!=b['polarity'],'not matched')
  prev=None
  for op,p,pol,(tag,k,arm) in S.schedule(c):
   page=raw[offset:offset+768];offset+=768
   # Electrical readout is not part of the state after cancel. W, age and RNG are.
   state=page[6:10]+page[24:216]
   if op==S.SAVE:
    start=state;fingerprints.append({'world':ci,'arm':tag,'sha':E.short(state),'snapshot':state.hex(),'page':offset//768-1})
   if op in (S.RESTORE,S.READ,S.CANCEL) or (op==S.SENSE and tag!='train'):need(state==start,'readout altered learning state')
   if op==215:need(state!=start and E.get(state[:4])==1,'scratch state not cleared')
   if op!=S.SENSE or tag not in ('test','fresh','position'):continue
   if arm in ('relevant','sham'):
    bitmask=E.get(p[8:10]);need(bitmask.bit_count()==8,'lesion size')
    nz.append([ci,k,arm,row['affectedNZ'][arm][k]])
   if tag=='test' and arm=='normal':
    if k%2==0:prev=page
    else:
     stats['differentActions']+=(page[0]^prev[0])&1
     stats['differentFinalActivity']+=page[252:264]!=prev[252:264]
   if tag=='test' and arm=='noRec':stats['recFeedbackAlteredActivity']+=page[216:264]!=h[k][216:264]
   if tag=='test' and arm=='normal':h[k]=page
  if ci>=8:
   for arm in ['sham','relevant']:stats[arm+'Nonzero']=sum(row['affectedNZ'][arm])
   need(stats['shamNonzero']==stats['relevantNonzero'],'lesion imbalance across families')
   tot.update(stats)
  panels.append(dict(index=ci,seed=c['seed'],reverse=c['rev'],layout=c['layout'],**stats))
 need(offset==len(raw),'truncated audit')
 conf=metrics['rows'][8:]
 def combine(seq):return {k:sum(z[k] for z in seq) for k in ('pairs','choices','predictions','unknown')}
 summary={k:combine([x['metrics'][k] for x in conf]) for k in conf[0]['metrics']}
 for model in conf[0]['baselines']:summary[model]=combine([x['baselines'][model]['test'] for x in conf])
 return dict(confirmation=summary,events=tot,byWorld=panels,trainingCheckpoints=fingerprints,affected=nz)

def main(mode):
 need(mode in ('rtl','board'),'rtl | board')
 if mode=='board':raw,receipt=wire()
 else:raw=build.full_sim();receipt={'scope':'RTL only'}
 z=E.all_cases(raw,source=mode);expect=read(D/'rtl_metrics.json');need({**z,'source':'rtl'}==expect,'score drift')
 review_data=review(raw,z);p=P if mode=='board' else D
 if mode=='board':retain(p/'board_metrics.json',z)
 retain(p/(mode+'_audit.json'),dict(source=mode,receipt=receipt,**review_data))
 print(mode,receipt.get('frames'),z['passesOf6'],review_data['events']);print(json.dumps(review_data['confirmation']))
 for e in z['rows'][8]['examples']:
  if e['arm']=='normal':print(e['page'],e['senses'],e['need'],e['readout'],e['action'],e['offlineTarget'])
if __name__=='__main__':main(sys.argv[1])
