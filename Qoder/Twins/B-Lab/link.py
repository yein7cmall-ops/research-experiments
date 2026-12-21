"""BLAB1 framing. The experiment is volatile. Never issue former B's opcodes."""
import json,hashlib,os,secrets,time
from functools import reduce
from operator import xor
from pathlib import Path
from contextlib import contextmanager
ROOT=Path(__file__).resolve().parent

def need(ok,msg):
    if not ok:raise ValueError(msg)
def seal(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def frame(cmd,seq,body):
    need(cmd in (0,1,2,3) and len(body)==11,'bad command')
    raw=bytes([105,150,cmd,seq])+bytes(body)
    return raw+bytes([reduce(xor,raw)])
def unpack(req,raw):
    need(len(raw)==27 and raw[:7]==b'\xa5\x5aBLAB1' and raw[7:10]==req[2:4]+req[-1:] and reduce(xor,raw[2:])==0,'BLAB1 未应答或帧不匹配，不代答')
    return raw[10:26]

def validate(rows):
    need(len(rows)<=32,'event bank full')
    prior={}
    for e in rows:
        need(set(e)<=set(('id','record','summary','annotation','supersedes')),'unknown event field')
        key=e['id'];v=e['record'];need(type(key)==str and key and key not in prior,'unique id required')
        need(len(v)==11 and all(type(x)==int and 0<=x<=255 for x in v),'event layout')
        need(all(v[n] for n in (0,1,2,6,7,8)) and v[9]==1 and v[10] in (1,2,3),'only explicit statements are learnable')
        if 'supersedes' in e:
            old=prior[e['supersedes']];need(old[:7]==v[:7] and old[7]<v[7],'invalid correction scope')
        prior[key]=v

def snapshot(rows,known):
    validate(rows);known_rows=[e for e in rows if e['record'][7]<=known]
    obsolete={e.get('supersedes') for e in known_rows};return [e for e in known_rows if e['id'] not in obsolete]

def explain(data,rows):
    status,degree,term,ticks=data[:4];rules=int.from_bytes(data[4:6],'little');size=int.from_bytes(data[14:],'little')
    need(size==len(rows) and status in range(4),'invalid evidence count/status')
    def sources(i):
        x=int.from_bytes(data[i:i+4],'little');need(x>>size==0,'source outside snapshot')
        return [r['id'] for n,r in enumerate(rows) if x>>n&1]
    need((status==0 and degree==0) or (status in (1,2) and degree in (1,2,4)) or (status==3 and 0<degree<8 and degree.bit_count()>1),'outcome inconsistent')
    return dict(status=['unknown','reported','hypothesis','conflict'][status],degree=degree.bit_length() if status in (1,2) else None,
                evidence=sources(6),outside=sources(10),surviving_masks=rules,example_mask=term,first_spike=ticks)

@contextmanager
def board(port):
    import serial
    from serial.tools.list_ports import comports
    need(port=='COM13' and [(x.device,x.location) for x in comports() if (x.vid,x.pid)==(0x1a86,0x7523)]==[(port,'1-4')],'专用端口不匹配')
    with serial.Serial(port=None,baudrate=115200,timeout=.7,write_timeout=.7) as io:
        io.dtr=False;io.rts=False;io.port=port;io.open();io.reset_input_buffer();n=secrets.randbelow(256);log=[]
        def call(op,payload):
            nonlocal n
            n=(n+1)&255;req=frame(op,n,payload);need(io.write(req)==len(req),'incomplete TX');rx=io.read(27);data=unpack(req,rx)
            log.append((req.hex(),rx.hex()));return data
        nonce=secrets.token_bytes(11);need(call(0,nonce)[5:]==nonce,'wrong firmware')
        yield call,log

def query(rows,fields,port='COM13'):
    need(len(fields)==8 and all(type(x)==int and 0<=x<=255 for x in fields) and all(fields[i] for i in (0,1,6,7)),'only query dimensions, epoch and cutoff allowed')
    live=snapshot(rows,fields[7]);q=fields+[0,0,0]
    with board(port) as (call,log):
        need(call(1,bytes(11))==bytes(16),'lab reset failed')
        for i,e in enumerate(live):
            r=bytes(e['record']);need(call(2,r)==bytes([i+1,0,0,0,0])+r,'wrong event echo')
        raw=call(3,q);decision=explain(raw,live)
        need(call(3,q)==raw,'unstable result')
    return {'version':'BLAB1','origin':'physical UART','input':fields,'history_sha':seal(rows),'record_ids':[e['id'] for e in live],'frames':log,'decision':decision}

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser();cli.add_argument('--confirmed-lab',required=True,choices=['COM13']);cli.add_argument('fields',nargs=8,type=int);args=cli.parse_args()
    # No text input, labels or switches for predicted answers. Only use after a verified lab configuration.
    events=json.loads((ROOT/'episodes.json').read_bytes())['episodes'];proof=query(events,args.fields,args.confirmed_lab)
    key=seal(proof);path=ROOT/('decision_'+str(time.time_ns())+'_'+key[:12]+'.json')
    with path.open('x',encoding='utf8') as out:
        json.dump({'sha256':key,'proof':proof},out,ensure_ascii=False,indent=2);out.flush();os.fsync(out.fileno())
    print(path.name,key,proof['decision'])
