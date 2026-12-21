"""BLAB3: the hardware executes full and single-attribute conditional projections separately."""
from pathlib import Path
from operator import xor
from functools import reduce
import sys,os,json,time,secrets
D=Path(__file__).resolve().parent;sys.path.insert(0,str(D.parent))
from contrast import diagnose,next_observation
from protocol import need,seal,snapshot,explain,scope,decode

def packet(op,sn,payload):
    need(op in (0,1,2,3,5,6) and len(payload)==11,'request layout')
    data=bytes([105,150,op,sn])+bytes(payload);return data+bytes([reduce(xor,data)])

def unpack(tx,rx):
    need(len(rx)==27 and rx[:7]==b'\xa5\x5aBLAB3' and rx[7:10]==tx[2:4]+tx[-1:] and reduce(xor,rx[2:])==0,'BLAB3 无对应应答，不能推断')
    return rx[10:26]

def steps(rows,q,nonce):
    need(len(q)==8 and all(type(x)==int and 0<=x<=255 for x in q) and all(q[i] for i in (0,1,2,6,7)),'query fields')
    live=snapshot(rows,q[7]);fields=q+[0,0,0];scan=scope(q[0],q[1],q[6],q[7]);
    return [(0,nonce),(1,[0]*11)]+[(2,e['record']) for e in live]+[(6,fields),(3,fields),(5,scan),(6,fields)]

def interpret(rows,q,raw,scan,combined):
    need(len(combined)==16 and combined[0]==163,'invalid join response')
    d=diagnose(rows,q,scan);reason=combined[1];need(reason in range(1,8),'invalid reason')
    need(combined[2]==sum(1<<i for i in d['possible']),'wrong axes')
    need(combined[4]==['unknown','reported','hypothesis','conflict'].index(raw['status']) and combined[7]==raw['first_spike'] and int.from_bytes(combined[12:14],'little')==raw['surviving_masks'],'changed unfiltered result')
    for n,field in enumerate(['witness','different_groups']):
        need(combined[14+n]==sum(1<<e['mask'] for e in scan['tested'] if e[field]),'counterexample summary')
    out={'raw':raw,'diagnosis':d,'reason':reason,'gap':next_observation(rows,q,d),'conditional':None}
    bitmap=int.from_bytes(combined[8:12],'little')
    if reason==1:
        need(len(d['possible'])==1 and not d['only_within_report'] and not d['incomplete'],'unsupported projection')
        axis=d['possible'][0];value=combined[3];level=value.bit_length();need(value in (1,2,4) and value&combined[5] and raw['surviving_masks']&(1<<(2<<axis)),'not supported by original scan')
        support=[e for i,e in enumerate(rows) if bitmap>>i&1];need(not bitmap>>len(rows) and len({e['record'][8] for e in support})>=2 and len({e['record'][2] for e in support})>=2,'support id')
        need(q[axis+3] and all(e['record'][axis+3]==q[axis+3] and e['record'][10]==level and e['record'][:2]==q[:2] and e['record'][6]==q[6] for e in support),'unmatched source')
        out['conditional']={'axis':axis,'degree':level,'ticks':combined[6],'sources':[e['id'] for e in support],'assumption':'one deterministic attribute, same period only','withhold_as_fact':True}
    else:need(combined[3]==0 and bitmap==0 and combined[6]==241,'answer when abstaining')
    return out

def parse(rows,q,transactions):
    live=snapshot(rows,q[7]);first=bytes.fromhex(transactions[0][0]);expected=steps(rows,q,first[4:15]);data=[]
    for i,((tx,rx),(op,payload)) in enumerate(zip(transactions,expected,strict=True)):
        tx=bytes.fromhex(tx);need(tx==packet(op,(first[3]+i)&255,payload),'request mismatch');body=unpack(tx,bytes.fromhex(rx))
        if op==0:need(body[5:]==payload,'handshake')
        if op==1:need(body==bytes(16),'old volatile evidence')
        if op==2:need(body==(i-1).to_bytes(5,'little')+bytes(payload),'event echo')
        if op in (3,5,6):data.append(body)
    need(len(data)==4 and data[0]==data[3],'query drift')
    return interpret(live,q,explain(data[1],live),decode(data[2],live),data[0])

def physical(rows,q,port):
    from serial.tools.list_ports import comports
    import serial
    need(port=='COM13' and [(x.device,x.location) for x in comports() if (x.vid,x.pid)==(0x1a86,0x7523)]==[(port,'1-4')],'unexpected port')
    frames=[];seq=secrets.randbelow(256);nonce=secrets.token_bytes(11)
    with serial.Serial(port=None,baudrate=115200,timeout=.8,write_timeout=.8) as io:
        io.dtr=False;io.rts=False;io.port=port;io.open();io.reset_input_buffer()
        for i,(op,payload) in enumerate(steps(rows,q,nonce)):
            tx=packet(op,(seq+i)&255,payload);need(io.write(tx)==16,'short write');rx=io.read(27);body=unpack(tx,rx)
            if not i:need(body[5:]==nonce,'chip identity')
            frames.append([tx.hex(),rx.hex()])
    return frames
