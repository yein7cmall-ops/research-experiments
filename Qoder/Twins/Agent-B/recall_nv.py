"""TWP2 only: do not clear or replay saved weights. Only add this turn's delta."""
from pathlib import Path
import argparse,json,sys,os
from nvlink import connect,need
import journal
ROOT=Path(__file__).resolve().parent
STATE=ROOT/'state.json'
DATA=json.loads((ROOT/'memory.json').read_bytes())
NAMES=DATA['概念']

def require(ok,why):need(ok,why)

def mask(tags):
    require(isinstance(tags,list) and 1<=len(tags)<=16 and all(type(i) is int and 0<=i<16 for i in tags),'概念编号须为 0..15')
    return sum(1<<i for i in set(tags))

def state():
    return json.loads(STATE.read_bytes())

def apply(s,event):
    require(isinstance(event,dict) and not (set(event)-{'tags','note','replace','point','scene'}),'字段无效')
    tags=event['tags'];bits=mask(tags);require(len(set(tags))<=5,'每轮至多五个主题')
    old=event.get('replace');note=event.get('note');point=event.get('point');scene=event.get('scene');ops=[]
    if old is not None:
        require(note is not None,'修订要注明新观点')
        prior=next((r for r in DATA['记忆']+list(s['notes'].values()) if r['id']==old),None)
        require(prior and old not in s['hidden'],'无效或已被修订的条目')
        if set(prior['线索'])!=set(tags):ops.append((3,mask(prior['线索'])))
        s['hidden'].append(old);s['notes'].pop(old,None)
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
    if old is None or ops:ops.append((2,bits))
    return bits,ops

def compute(s,bits,h):
    cards=[r for r in DATA['记忆']+list(s['notes'].values()) if r['id'] not in s['hidden']]
    times=list(h.request(1,bits));need(all(23<=v<=48 or 16<=v<=22 for v in times),'无效放电时延')
    activity=[48-t for t in times]
    def relevance(c):
        a=c['线索'];return sum(activity[i] for i in a)/len(a)
    matches=sorted((r for r in cards if relevance(r)>0),key=relevance,reverse=True)
    return {'运行':'TWP2 实板 · EEPROM','代次':s['nv']['generation'],'轮次':s['turn'],'时延':times,'相关记忆':matches[:5],
            '新说明':list(s['notes'].values())[-5:],'失效编号':s['hidden'],'空间':s['space'] if bits&64 else {}}

def main():
    p=argparse.ArgumentParser();p.add_argument('tags',nargs='*',type=int);mode=p.add_mutually_exclusive_group();mode.add_argument('--event',action='store_true');mode.add_argument('--status',action='store_true');mode.add_argument('--resume',action='store_true');p.add_argument('--confirmed-uart',required=True);args=p.parse_args()
    require(args.confirmed_uart=='COM13','B 仅支持已核实的 COM13 实板，禁止本机代答')
    lock=ROOT/'.busy';handle=lock.open('x')
    try:
        s=state();pending=(ROOT/'pending.json').exists()
        with connect(args.confirmed_uart) as h:
            if args.status:
                gen,m=journal.checked(h);info={'轮次':s['turn'],'条数':len(DATA['记忆']),'板端':'TWP2 COM13','存档':h.status(),'同步':s.get('nv')==dict(generation=gen,digest=journal.digest(m)),'待恢复':pending};print(json.dumps(info,ensure_ascii=False));return
            if args.resume:
                s=journal.resume(h,ROOT);print('已恢复已提交的学习，轮次',s['turn']);return
            need(not pending,'需先核对未完成的更新并用 --resume 恢复，不得重复提交')
            need('nv' in s,'请先核实迁移结果及绑定板端代次')
            if args.event:
                require(not args.tags,'用单一事件');ev=json.loads((ROOT/'input.json').read_bytes())
            else:ev={'tags':args.tags}
            bits,ops=apply(s,ev);journal.learn(h,ROOT,s,ops)
            if args.event:(ROOT/'input.json').unlink()
            try:out=compute(s,bits,h)
            except Exception as e:raise RuntimeError('学习已保存，但读出失败，请勿重复提交') from e
            print(json.dumps(out,ensure_ascii=False))
    finally:handle.close();lock.unlink(missing_ok=True)

if __name__=='__main__':
    try:main()
    except Exception as e:print('停止：'+str(e),file=sys.stderr);sys.exit(1)
