"""Experimenter: create balanced sequences, do not choose an action. Inputs are versioned.
The testbench and hardware runner reveal only the obtained single outcome, in a later frame.
"""
from pathlib import Path
import sys,struct,hashlib,json,random
ROOT=Path(__file__).resolve().parent;B=ROOT.parent/'B-001';sys.path.insert(0,str(B))
import protocol as base
from protocol import need
from prepare import sha
NEW,SENSE,RESULT,CANCEL,SAVE,RESTORE,READ=range(208,215)
PILOT=[3101,3102];TEST=list(range(4101,4107))
PINS={'plan.json':'efe373896c4f41195e4de0b7d7dc588e0b3164c533320426cd1f512c6cf5be75','method.json':'184f7951cba217f7558bff9a26b2f50dd336fcbd425a1f74bdf6a887ab3cc2ea'}
for k,h in PINS.items():need(sha(ROOT/k)==h,'plan changed: '+k)

def cohort(seed,rev,layout):
 r=random.Random(seed);perm=r.sample(range(16),16)
 code=lambda cells:sum(1<<perm[i] for i in cells)
 letters=[code(range(4*i,4*i+4)) for i in range(4)]
 neutral=[code(range(i,16,4)) for i in range(4)]
 tape=r.randint(1,65535)
 def case(family,order,need1,filler,swap):
  base=2*family;first=letters[base+order];second=letters[base+1-order];x=(first,second,neutral[filler],neutral[3])
  # Apparatus rule only. Neither family, order, reversal nor expected result is transmitted in SENSE.
  return dict(x=x,d=need1,side=swap,polarity=order^family^rev^swap,family=family,order=order)
 def block(filler,swap):return [case(f,o,d,filler(d),swap) for f in range(2) for d in range(2) for o in range(2)]
 train=[]
 for _ in range(12):
  v=block(lambda d:d,layout);r.shuffle(v);train.extend(v)
 test=block(lambda d:1-d,layout);fresh=block(lambda d:2,layout);position=block(lambda d:1-d,1-layout)
 return dict(seed=seed,rev=rev,layout=layout,rng=tape,train=train,test=test,fresh=fresh,position=position)

def trials(seeds):return [cohort(s,r,m) for s in seeds for r in [0,1] for m in [0,1]]

def schedule(c):
 # (op, payload, hidden polarity on feedback only, metadata for the assessor)
 def observe(tag,i,e,condition='normal'):
  x=e['x'];cut=x[0]|x[1] if condition=='relevant' else (65535^(x[0]|x[1])) if condition=='sham' else 0
  mode=e['d']+2*e['side']+4*int(condition=='noRec')+8*int(condition=='noTime')
  return (SENSE,struct.pack('<5HB',*x,cut,mode),0,(tag,i,condition))
 for frozen in (False,True):
  arm='frozen' if frozen else 'normal'
  yield NEW,struct.pack('<H',c['rng']),0,(arm,-1,'init')
  for i,e in enumerate(c['train']):
   yield observe('train',i,e,arm)
   yield RESULT,bytes([2*int(frozen)]),e['polarity'],('feedback',i,arm)
  yield SAVE,b'',0,(arm,-1,'checkpoint')
  # No test flag exists on the stimulus. CANCEL is sent only after its prediction.
  for tag,conditions in ([('test',['frozen'])] if frozen else [('test',['normal','relevant','sham','noTime','noRec']),('fresh',['normal']),('position',['normal'])]):
   for i,e in enumerate(c[tag]):
    for cond in conditions:
     yield observe(tag,i,e,cond);yield CANCEL,b'',0,(tag,i,'cancel')
  if not frozen:
   # Overwrite working state only; full bank and RNG are restored on the board.
   yield 215,b'',0,('restore',-1,'erase')
   yield RESTORE,b'',0,('restore',-1,'reload')
   yield observe('check',0,c['test'][0]);yield CANCEL,b'',0,('check',0,'cancel')
  yield READ,b'',0,(arm,-1,'endpoint')

def encode(op,p,pol,committed):
 if op==RESULT:
  need(committed in (0,1),'missing choice')
  p=bytes([p[0]|(pol^committed)])
 return base.tx(op,p)

def vectors(folder,cases):
 count=0
 with (folder/'commands.in').open('x') as f:
  for c in cases:
   for op,p,y,_ in schedule(c):
    print(f'{op:02x}',p.ljust(32,b'\0')[::-1].hex(),y,file=f);count+=1
 return count

def rtl(folder):
 import binascii
 with (folder/'sim.hex').open('rb') as f:
  # Fixed words are printed in hexadecimal, each packet contains 128 of them.
  data=binascii.unhexlify(f.read().replace(b'\n',b'').replace(b'\r',b''))
 need(len(data)%768==0,'truncated RTL');return b''.join(data[i:i+6][::-1] for i in range(0,len(data),6))

CASES=trials(PILOT+TEST)
PAGES=len(list(schedule(CASES[0])))
J=[(i,c,*step) for i,c in enumerate(CASES) for step in schedule(c)]
need(PAGES==522 and len(J)==16704,'bounded trial')

def project():return ['learn.v','prob.v','twin_b.v','hh_latency.v','build.tcl','twin_b.fdc','test.sv','sim.sh','uart_tb.sv','schedule.py','plan.json','method.json','details.json']
