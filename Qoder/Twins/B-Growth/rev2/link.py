"""BGRW2 only. Never falls back to a simulated pattern or names a concept."""
import secrets,struct,time,json,hashlib
from contextlib import contextmanager
from pathlib import Path
from operator import xor
from functools import reduce
R=Path(__file__).resolve().parent
RESET=int('4247524f57544852455354',16)
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def need(b,why):
    if not b:raise ValueError(why)

def packet(op,n,arg=0):
    need(op==0 or 16<=op<=31,'unsupported opcode')
    req=bytes([105,150,op,n])+arg.to_bytes(11,'little')
    return req+bytes([reduce(xor,req)])

def decode(tx,rx):
    need(len(rx)==27 and rx[:7]==b'\xa5\x5aBGRW2' and rx[7:10]==tx[2:4]+tx[-1:] and reduce(xor,rx[2:])==0,'wrong BGRW2 frame or no response')
    return rx[10:26]

def edge(a):
    v=int.from_bytes(a[2:4],'little');return tuple(((v>>k&31)^16)-16 for k in (0,5))

def status(d):
    need(len(d)==16 and d[0]==19,'invalid status')
    return dict(zip(['cells','records','observations','pruned','sweeps','conflicts','suppressed'],struct.unpack('<BBHHHHI',d[1:15])))

def sample(x,first=False,feedback=None):
    need(0<x<65536,'unsigned nonempty 16-bit pattern required')
    v=x+(int(first)<<48)
    if feedback:
        obj,source,value,epoch=feedback
        need(all(1<=x<=255 for x in (obj,source,epoch)) and value in (1,2,3),'invalid event')
        v+=int.from_bytes(bytes([obj,source,value,epoch]),'little')<<16
    return (18 if feedback else 16,v)

@contextmanager
def hardware():
    import serial
    from serial.tools.list_ports import comports
    need([(x.device,x.location) for x in comports() if (x.vid,x.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'wrong port or device')
    with serial.Serial(port=None,baudrate=115200,timeout=1,write_timeout=.8) as io:
        io.dtr=False;io.rts=False;io.port='COM13';io.open();io.reset_input_buffer();seq=secrets.randbelow(256);log=[]
        def call(op,arg=0):
            nonlocal seq
            tx=packet(op,seq,arg);seq=(seq+1)&255;need(io.write(tx)==16,'short request');rx=io.read(27);data=decode(tx,rx);log.append([tx.hex(),rx.hex()]);return data
        token=secrets.token_bytes(11);r=call(0,int.from_bytes(token,'little'));need(r[5:]==token and r[4]==71,'unexpected design')
        yield call,log

if __name__=='__main__':
    with hardware() as (call,log):print(status(call(19)))
