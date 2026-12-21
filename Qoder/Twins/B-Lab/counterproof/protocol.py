"""BLAB2. Decode disproofs, not new preferences. A disproof belongs to a named scope only."""
from pathlib import Path
from operator import xor
from functools import reduce
import sys,struct,json,secrets,os,time
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from link import need,seal,snapshot,explain
FIELDS=['class','context','condition']

def send(op,sn,data):
    need(op in (0,1,2,3,5) and len(data)==11,'bad request')
    v=bytes([105,150,op,sn])+bytes(data);return v+bytes([reduce(xor,v)])

def response(req,rx):
    need(len(req)==16 and reduce(xor,req)==0,'invalid request')
    need(len(rx)==27 and rx[:7]==b'\xa5\x5aBLAB2' and rx[7:10]==req[2:4]+req[-1:] and not reduce(xor,rx[2:]),'BLAB2 无有效回执，禁止代答')
    return rx[10:26]

def scope(actor,rel,period,cutoff):
    need(all(type(n)==int and n in range(1,256) for n in (actor,rel,period,cutoff)),'scope')
    return [actor,rel,0,0,0,0,period,cutoff,0,0,0]

def decode(data,rows):
    x=int.from_bytes(data,'little');ver,seen,bad,cross=data[:4]
    need(ver==194 and (x>>112)==len(rows) and not bad&~seen and not cross&~bad and not seen&1,'invalid report')
    def pair(off):
        a,b=(x>>off)&31,(x>>(off+5))&31
        need(a<b<len(rows),'witness outside evidence');return [rows[a]['id'],rows[b]['id']]
    out=[]
    for t in range(1,8):
        bit=1<<t;witness=pair(32+(t-1)*10) if bad&bit else []
        out.append({'mask':t,'fields':[name for i,name in enumerate(FIELDS) if t&(1<<i)],
            'status':'insufficient_alone' if bad&bit else 'not_refuted' if seen&bit else 'no_comparable_pair',
            'witness':witness,'different_groups':bool(cross&bit)})
    return {'tested':out,'different_periods_not_a_conflict':pair(102) if (x>>102)&1023 else []}

def exchange(rows,q,io,seq,kind):
    log=[]
    def request(op,data):
        nonlocal seq
        seq=(seq+1)&255;req=send(op,seq,data);rx=io(req);r=response(req,rx);log.append([req.hex(),rx.hex()]);return r
    nonce=secrets.token_bytes(11);need(request(0,nonce)[5:]==nonce,'not a BLAB2 device')
    need(request(1,bytes(11))==bytes(16),'failed to clear experiment RAM')
    for i,e in enumerate(rows):
        raw=bytes(e['record']);need(request(2,raw)==bytes([i+1,0,0,0,0])+raw,'bad event echo')
    data=request(kind,q);need(data==request(kind,q),'read changed without learning')
    return log,decode(data,rows) if kind==5 else explain(data,rows)

def hardware(events,q,port,kind=5):
    import serial
    from serial.tools.list_ports import comports
    need(kind in (3,5) and len(q)==11 and not any(q[8:]) and all(q[k] for k in (0,1,6,7)),'query only')
    if kind==5:need(not any(q[2:6]),'cannot specify a preferred comparison')
    rows=snapshot(events,q[7]);need(port=='COM13' and [(x.device,x.location) for x in comports() if (x.vid,x.pid)==(0x1a86,0x7523)]==[(port,'1-4')],'wrong port')
    with serial.Serial(port=None,baudrate=115200,timeout=.8,write_timeout=.8) as uart:
        uart.dtr=False;uart.rts=False;uart.port=port;uart.open();uart.reset_input_buffer()
        def io(req):
            need(uart.write(req)==16,'short write');return uart.read(27)
        frames,answer=exchange(rows,q,io,secrets.randbelow(256),kind)
    proof={'protocol':'BLAB2','origin':'serial','operation':kind,'scope':q,'history_sha':seal(events),'rows':[r['id'] for r in rows],'frames':frames,'result':answer}
    dest=D/('receipt_'+str(time.time_ns())+'.json')
    with dest.open('x',encoding='utf8') as f:json.dump({'digest':seal(proof),'proof':proof},f,indent=2);f.flush();os.fsync(f.fileno())
    return dest,answer

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser();cli.add_argument('--confirmed-blab2',choices=['COM13'],required=True);cli.add_argument('dimensions',nargs='+',type=int)
    args=cli.parse_args();v=args.dimensions;need(len(v) in (4,8),'4 scope or 8 query fields')
    data=json.loads((D.parent/'episodes.json').read_bytes())['episodes'];print(hardware(data,scope(*v) if len(v)==4 else v+[0]*3,args.confirmed_blab2,5 if len(v)==4 else 3))
