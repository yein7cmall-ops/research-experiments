"""Read-only hardware evidence check. Does not import the device driver."""
import struct,json
import study as U,build_fusion as build
from study import ROOT,T,E,need,sha
from audit import identity,crc
D=build.D;P=D/'physical'
def read(p):return json.loads(p.read_bytes())
def main():
 r=read(P/'receipt.json');b=read(D/'build_receipt.json');back=read(P/'recovered.json');load=read(P/'load.json')
 need(r['ok'] and r['restored'] and r['verified']==r['originalChecks']==2151 and r['pages']==len(U.J) and r['pilotPassed'],'incomplete')
 need(r['build']==sha(D/'build_receipt.json') and r['runner']==sha(ROOT/'run_board.py') and b['sources']==build.check(),'changed inputs');build.verify_sources()
 for f,h in r['files'].items():need(sha(P/f)==h,'archive drift')
 need(load['sbit']==b['bit'] and load['svf']==b['svf'] and back['receipt']['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and back['receipt']['svf']=='d807ca3150864d925f51f6f1e93037417b1b4add0465ff19ea49a701de87b2ca','load identity')
 for rec in [load,back['receipt']]:need(rec['id']==['0x603899']*3 and rec['done'] and rec['bytes']==9188552,'image')
 before=read(P/'before.json')['frames'][1:];after=back['frames'][-2151:]
 need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)) and r['beforeSweeps']<=back['target']<=r['afterSweeps'],'recovery')
 raw=(P/'board.bin').read_bytes();need(raw==build.full_sim() and E.short(raw)==b['simSHA'],'rtl drift')
 last=0;sn=None;motor=None;feedback=blind=0
 with (P/'wire.bin').open('rb') as f:
  for i in range(-3,len(U.J)+1):
   ts,end,n,k=struct.unpack('<QQHH',f.read(20));tx=f.read(n);rx=f.read(k);seq=E.get(tx[3:5]);need(ts>=last and end>=ts and (sn is None or seq==sn+1) and crc(tx) and crc(rx) and rx[:5]==b'CY'+tx[2:5],'frame');sn=seq;last=end
   if i<0 or i==len(U.J):need(n==k==7 and tx[:3]==b'CX?','probe');continue
   idx,c,op,p,pol,meta=U.J[i];need(tx[:3]==b'CX3' and tx[5:-2]==U.encode(op,p,pol,motor) and rx[5:-2]==raw[i*768:(i+1)*768],'wire')
   if op==U.SENSE:need(motor is None and not pol and not any(tx[17:-2]),'leak');motor=rx[5]&1
   elif op in (U.RESULT,U.CANCEL):need(motor is not None,'pending');motor=None;feedback+=op==U.RESULT;blind+=op==U.CANCEL
   else:need(motor is None,'unfinished')
  need(not f.read(1) and motor is None,'end')
 metrics=U.report(raw,'physical',read(D/'controls.json'));need({**metrics,'source':'rtl'}==read(D/'rtl_metrics.json') and sha(D/'rtl_metrics.json')==b['metrics'],'report mismatch')
 examples=[];explore=[];miss=0
 for i,(row,c) in enumerate(zip(metrics['rows'],U.CASES)):
  q=row['records']['hold'];explore.extend([row['seed']] if q[0]['explore'] else []);miss+=sum(not a['choice'] and not a['explore'] for a in q)
  if row['seed']==7102:
   examples.append(dict(history=c['h'],firstWeightUpdates=row['updates'][:4],cases=[dict(question=c['test'][j],absolutePage=i*U.PAGES+q[j]['page'],**q[j]) for j in range(4)]))
 summary=dict(pages=len(U.J),feedback=feedback,withoutFeedback=blind,source='S03 FPGA; controls in offlineOnly are software only',restored=r['verified'],sweeps=[r['beforeSweeps'],r['afterSweeps']],seconds=r['wall'],wireSHA=sha(P/'wire.bin'),exploreSeeds=sorted(set(explore)),errorsOutsideExploration=miss,examples=examples)
 T.write(P/'board_metrics.json',metrics);T.write(P/'audit.json',summary);print(summary);print(metrics['passes'],metrics['totals']['hold'],metrics['totals']['swap'])
if __name__=='__main__':main()
