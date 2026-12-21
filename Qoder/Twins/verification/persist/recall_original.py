"""Agent B: hardware only for conversation. The mirror is a test oracle, not an answer source."""
from pathlib import Path
from functools import reduce
from operator import xor
import argparse, json, os, re, sys, tempfile

ROOT=Path(__file__).resolve().parent
STATE=ROOT/'state.json'
DATA=json.loads((ROOT/'memory.json').read_bytes())
NAMES=DATA['概念']
MS=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]


def require(ok,why):
    if not ok: raise ValueError(why)


def mask(tags):
    require(1<=len(tags)<=16 and all(type(i) is int and 0<=i<16 for i in tags),'概念编号须为 0..15')
    return sum(1<<i for i in set(tags))


def simulate(seq):
    w=[[0]*16 for _ in range(16)]
    for op,bits in seq:
        if op==4:w=[[0]*16 for _ in range(16)]
        on=[j for j in range(16) if bits>>j&1]
        if op in (2,3):
            for j in on:
                for k in on:
                    if j!=k:w[j][k]=max(0,min(15,w[j][k]+(1 if op==2 else -1)))
        yield [MS[min(40,(21 if bits>>j&1 else 8)+sum(w[j][k] for k in on))] for j in range(16)]


def physical(seq,port):
    import serial
    from serial.tools.list_ports import comports
    require(port=='COM13' and [(p.device,p.location) for p in comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')], '未检测到原先核实的 CH340 COM13，停止')
    with serial.Serial(port=None,baudrate=115200,timeout=.7,write_timeout=.7) as link:
        link.dtr=False;link.rts=False;link.port=port;link.open();link.reset_input_buffer()
        for n,(op,bits) in enumerate(seq):
            data=bytes([op,n%256,bits&255,bits>>8]);req=b'\xd7\x3c'+data
            link.write(req+bytes([reduce(xor,req)]));r=link.read(27)
            require(len(r)==27 and r[:6]==b'\xa5\x5aTWB1' and r[6:10]==data and reduce(xor,r[2:])==0,'B 串口签名、回显或校验错误；停止，不使用模拟替代')
            require(all(x in MS[8:] for x in r[10:26]),'无效放电数据')
            yield list(r[10:26])


def state():
    return json.loads(STATE.read_bytes()) if STATE.exists() else {'turn':0,'history':[],'notes':{},'space':{},'hidden':[]}


def apply(s,event):
    require(isinstance(event,dict) and not (set(event)-{'tags','note','replace','point','scene'}),'字段无效')
    tags=event['tags'];bits=mask(tags);require(len(set(tags))<=5,'每轮至多五个主题')
    old=event.get('replace');note=event.get('note');point=event.get('point');scene=event.get('scene')
    if old is not None:
        require(note is not None,'修订要注明新观点')
        prior=next((r for r in DATA['记忆']+list(s['notes'].values()) if r['id']==old),None)
        require(prior and old not in s['hidden'],'无效或已被修订的条目')
        s['hidden'].append(old)
        if old in s['notes']:del s['notes'][old]
    if note is not None:
        require(isinstance(note,str) and 0<len(note.strip())<=180,'仅接受简短的本人明确陈述')
        mid='n'+str(s['turn']+1);s['notes'][mid]={'id':mid,'来源':'本人对话更新','线索':tags,'内容':note}
    if point is not None:
        require(isinstance(scene,str) and 0<len(scene)<=32 and type(point) is dict and len(point)<=16,'需要场景名和位置表')
        for obj,xyz in point.items():
            require(0<len(obj)<=32 and isinstance(xyz,list) and len(xyz)==3 and all(type(v) in [int,float] and abs(v)<=1000000 for v in xyz),'坐标无效')
        s['space'].setdefault(scene,{}).update(point)
    s['turn']+=1
    if note is None and len(set(tags))>1:s['history']=(s['history']+[bits])[-64:]
    return bits


def compute(s,bits,port=None):
    cards=[r for r in DATA['记忆']+list(s['notes'].values()) if r['id'] not in s['hidden']]
    # Full reconstruction after an identity handshake; on reconnect nothing depends on stale SRAM.
    seq=[(0,0),(4,0)]+[(2,mask(r['线索'])) for r in cards]+[(2,v) for v in s['history']]+[(1,bits)]
    require(port is not None, 'B 需要实际开发板，未配置专用串口；不回退到模拟')
    times=list(physical(seq,port))[-1]
    activity=[48-t for t in times]
    def relevance(c):
        a=c['线索'];return sum(activity[i] for i in a)/len(a)
    matches=sorted((r for r in cards if relevance(r)>0),key=relevance,reverse=True)
    return {'运行':'TWB1 串口已应答','轮次':s['turn'],'时延':times,'相关记忆':matches[:5],
            '新说明':list(s['notes'].values())[-5:],'失效编号':s['hidden'],'空间':s['space'] if bits&64 else {}}


def write(data):
    fd,tmp=tempfile.mkstemp(dir=ROOT,prefix='.b-')
    try:
        with os.fdopen(fd,'w',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,STATE)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def main():
    p=argparse.ArgumentParser();p.add_argument('tags',nargs='*',type=int);p.add_argument('--event',action='store_true');p.add_argument('--status',action='store_true');p.add_argument('--confirmed-uart');args=p.parse_args()
    if args.status:
        info={'概念':dict(enumerate(NAMES)),'轮次':state()['turn'],'条数':len(DATA['记忆']),'板端':'未探测，不可代答'}
        if args.confirmed_uart:
            import secrets
            nonce=secrets.randbits(16)
            info['时延']=list(physical([(0,nonce)],args.confirmed_uart))[0]
            info['板端']='TWB1 已应答 · '+args.confirmed_uart
        print(json.dumps(info,ensure_ascii=False));return
    require(args.confirmed_uart=='COM13','B 仅支持已核实的 COM13 实板，禁止本机代答')
    if args.event:
        require(not args.tags,'用单一事件');ev=json.loads((ROOT/'input.json').read_bytes())
    else:ev={'tags':args.tags}
    lock=ROOT/'.busy'
    with lock.open('x') as f:
        try:
            s=state();bits=apply(s,ev);out=compute(s,bits,args.confirmed_uart);write(s)
        finally:
            f.close();lock.unlink(missing_ok=True)
    if args.event:(ROOT/'input.json').unlink()
    print(json.dumps(out,ensure_ascii=False))

if __name__=='__main__':
    try:main()
    except Exception as e:print('未完成本轮：'+str(e),file=sys.stderr);sys.exit(1)
