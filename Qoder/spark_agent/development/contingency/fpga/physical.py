"""One guarded temporary CRAM experiment. No network, Flash or EEPROM operations."""
import sys,os,zipfile,json,hashlib,time,binascii,secrets,subprocess as sp,struct
from pathlib import Path
import guard as G
from guard import need
import serial
from serial.tools.list_ports import comports
R=G.HERE;O=R/'physical';V=G.TWINS/'verification';sys.path.insert(0,str(G.REV));import load_trace as old
L=old.L;orig=L.BIT,L.SVF,L.BIT_SHA,L.SVF_SHA
rel=R/'release_d7ff24ccb7';new=(rel/'twin_b.sbit',rel/'growth.svf','d7ff24ccb77dfa7db1779a6fb2f7dc1fcc526d7b3d70f5dfc0952e713e4cd3a1','38812a94d1a808cf268c7379a0f68e69428069daad9ac190cbea91b062c3356b')
sha=lambda x:hashlib.sha256(x).hexdigest()
def save(name,z):
 with (O/name).open('x',encoding='utf8') as f:json.dump(z,f,ensure_ascii=False,indent=1)
def image(bundle):
 L.BIT,L.SVF,L.BIT_SHA,L.SVF_SHA=bundle
 need(len(L.image())==9188552,'bad size')
def inputs():
 G.pending();G.files=G.verified();G.link=G.module('link',G.files);G.trace=G.module('trace',G.files)
 need(G.link.sha(G.BASE)=='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e','guard mismatch')
 with zipfile.ZipFile(G.BASE) as z:
  for k,v in G.files.items():need(z.read(k)==v,'bad zip')
  snap=json.loads(z.read('guard.json'))
 state,target,blank,replies=G.validate(snap)
 meta=json.loads((rel/'manifest.json').read_bytes());need(meta['bit']==new[2] and meta['svf']==new[3] and sorted(meta['ports'])==sorted(old.META['ports']),'pin mismatch')
 need(all(G.link.sha(R/k)==v for k,v in meta['sources'].items()),'build mismatch')
 image(new);image(orig)
 raw=(R/'stimuli.bin').read_bytes();need(sha(raw)=='ef157b1b5c0e8fdde0bc0fb0f7cab44d03df0142c590c0e885612f0e4899da54','input changed')
 return raw,state,target,blank,replies

def load(bundle):
 image(bundle);G.pending();prior=set(V.glob('cram_*.json'));sys.argv[1:]=['load-twin-b-cram'];L.main();created=set(V.glob('cram_*.json'))-prior;need(len(created)==1,'receipt ambiguous');return created.pop()
def frame(b):return b+struct.pack('<H',binascii.crc_hqx(b,65535))
def uart():
 need([(p.device,p.location) for p in comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'USB changed')
 io=serial.Serial(port=None,baudrate=1000000,timeout=.65,write_timeout=.7);io.port='COM13';io.dtr=False;io.rts=False;io.open();io.reset_input_buffer();return io

def experiment(raw):
 started=time.monotonic();sn=secrets.randbelow(30000);seeds=[811001,821001]+[x+i for x in [811001,821001] for i in range(1,128)]
 with uart() as io, (O/'wire.bin').open('xb',buffering=0) as wire:
  def call(data):
   nonlocal sn
   seq=struct.pack('<H',sn);sn=(sn+1)%65536;typ=b'3' if data else b'?';tx=frame(b'CX'+typ+seq+data);n=775 if data else 7
   t=time.time_ns();need(io.write(tx)==len(tx),'short write');rx=io.read(n)
   wire.write(struct.pack('<QHH',t,len(tx),len(rx))+tx+rx)
   need(len(rx)==n and rx[:5]==b'CY'+typ+seq and frame(rx[:-2])==rx,'bad serial frame '+str((sn-1,len(rx),rx[:12].hex())))
   return rx[5:-2]
  for _ in range(3):call(b'')
  print('CX3 hardware challenge OK',flush=True)
  for number,seed in enumerate(seeds,1):
   k=(seed-811001 if seed<821001 else 128+seed-821001)*52734
   with (O/f'{seed}.bin').open('xb') as f:
    for i in range(k,k+52734,561):f.write(call(raw[i:i+561]))
   if number<=2:
    a=sp.run(['node','host.cjs','check',str(seed),str(O/f'{seed}.bin')],cwd=R,stdout=sp.PIPE,timeout=20)
    d=json.loads(a.stdout);save('pilot_'+str(seed)+'.json',d);need(a.returncode==0 and d['ok'] and d['recordsMatch'] and d['steps']==12032,'pilot mismatch '+str(d['differences'][:1]))
    print('PILOT PASS',seed,d['steps'],'comparisons; archived match',flush=True)
   if number<=2 or number%8==0:
    elapsed=time.monotonic()-started
    print('FPGA verified CRC',number,'/256 main',2048*number,'incl controls',12032*number,'seconds',round(elapsed,2),'estimated remaining (s)',round(elapsed*(256-number)/number),flush=True)
  call(b'')

def main():
 mode=sys.argv[1:];need(mode in [['preflight'],['load-run-restore']],'explicit mode required');os.chdir(R)
 raw,state,target,blank,replies=inputs();rec=G.observe();actual=G.decode(rec['frames']);target=G.compare(actual,state,target,(rec['end_ns']-rec['start_ns'])/1e9)
 with L.cable() as link:
  ids=[hex(link.identify()) for _ in range(3)];link.reset();link.idle();v=link.status();need(v==0x81ffca0,'unexpected initial status')
 print('preflight PASS',ids,hex(v),target,'all original reads, no pending transactions, both images checked',flush=True)
 if mode==['preflight']:return
 need(not list(O.iterdir()),'output not empty')
 save('before.json',rec);save('pins.json',{k.name:G.link.sha(k) for k in R.iterdir() if k.suffix in ('.cjs','.py','.v','.sv','.bin','.zip')})
 t0=time.monotonic();receipt=load(new)
 try:
  save('load.json',json.loads(receipt.read_bytes()));experiment(raw)
 finally:
  print('Restoring original CRAM and experimental state',flush=True)
  receipt=load(orig);target+=int((time.monotonic()-t0)/30)
  log=G.restore(state,target,blank,replies,fresh_receipt=receipt)
  save('recovered.json',{'receipt':json.loads(receipt.read_bytes()),'target':target,'frames':log,'verified':len(G.SCAN)})
  print('Restoration verified, sweeps advanced to',target,flush=True)
 print('END',flush=True)
if __name__=='__main__':main()
