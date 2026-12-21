"""对已封存三种子输出做事后诊断。仅用标准库，不写结果，不训练，不联网。"""
from pathlib import Path
from collections import Counter, defaultdict
import gzip, json, hashlib
root=Path(__file__).resolve().parents[2]/'work/day8_full'
run=root/'workspace/joint'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def lines(path):
    with (gzip.open if path.suffix=='.gz' else open)(path,'rt',encoding='utf-8-sig') as f:
        return [json.loads(s) for s in f if s.strip()]
def key(v):
    return v[0],tuple(v[1])
def main():
    if not __debug__: raise ValueError('请保留 Python 断言')
    cfg=read(run/'selection.json')
    manifest=read(run/'answers.json')
    report=read(run/'report.json')
    assert sha(run/'selection.json')==manifest['seal']==report['lock']
    assert sha(run/'answers.json')==report['answers']
    files=['source/joint/'+t+'/holdout.jsonl' for t in ['inputs','labels']]
    assert all(sha(root/p)==cfg['dataset'][p] for p in files)
    xx,yy=[lines(root/p) for p in files]
    assert len(xx)==len(yy)==384 and len({x['id'] for x in xx})==384
    examples={'d50eea0ef8822229','a8858e95968cb4f9','87ce781afa87941d','fe585f17612e3206'}
    data={};fixed=[];pairs_by_seed=[]
    for seed in [1214,7919,2027]:
        tag='tuned-'+str(seed)
        team=cfg['models'][tag]['select']['complement']
        f=run/'checks'/tag/'holdout.jsonl.gz'
        assert sha(f)==manifest['decisions'][tag+'/holdout']
        qq=lines(f)
        base=report['parts']['holdout']['seeds'][tag]
        tokens=sum(q['tokens'] for q in qq)
        assert tokens==base['tokens']==32204 and sum(q['output'] for q in qq)==0
        groups=defaultdict(Counter);methods=defaultdict(Counter);pairs=defaultdict(list);shown={}
        for x,y,q in zip(xx,yy,qq,strict=True):
            assert x['id']==y['id']==q['id'] and len(q['ranks'])==13
            gold=key([y['action'],y['targets']])
            pool={k:key(q['candidates'][k]) for k in q['ranks']}
            trio=[pool[k] for k in team]
            freq=Counter(trio); vote=max(trio,key=freq.get)
            pick=pool[max(team,key=q['ranks'].get)]
            for method,a in [('vote',vote),('judge',pick)]:
                assert pool[q['selectors']['complement_'+method]]==a
                methods[method].update(good=int(a==gold and gold[0]=='WRITE'),bad=int(a!=gold and a[0]=='WRITE'),
                    miss=int(a[0]!='WRITE' and gold[0]=='WRITE'),exact=int(a==gold))
            g=groups[{3:'全票相同',2:'二比一',1:'三种不同'}[freq[vote]]]
            g.update(题数=1,投票正确=int(vote==gold),其他候选正确=int(vote!=gold and gold in trio),
                     三种全错=int(gold not in trio),全部十三种都错=int(gold not in pool.values()))
            if y['trial']==0:
                pairs[y['cluster'],y['lang']].append((gold,pool))
            if x['id'] in examples:
                shown[x['id']]=dict(题目=x['text'],标注=gold,三种读法=trio,按票数=vote,按校准=pick,
                                     十三种里答对的数量=sum(a==gold for a in pool.values()))
        for method,c in methods.items():
            assert all(c[k]==base['stats']['complement_'+method][k] for k in c)
        assert len(pairs)==96 and len(shown)==4
        same=set();blind=set();both_possible=set()
        for idx,items in pairs.items():
            (g,a),(h,b)=items
            assert g!=h and a.keys()==b.keys()
            if a==b:same.add(idx)
            if len(set(a.values())|set(b.values()))==1:blind.add(idx)
            if g in a.values() and h in b.values():both_possible.add(idx)
        fixed.append(blind);pairs_by_seed.append(same)
        data[tag]=dict(每方案输入=tokens,生成=0,读法=team,三种读法分组=groups,得分=methods,
             正反题=dict(总对数=len(pairs),十三种读法各自都没换答案=len(same),
             两侧所有读法给同一答案=len(blind),两侧均有可选的正确提案=len(both_possible)),原例=shown)
    data['三次训练都如此']=dict(十三种读法各自都没换答案=len(set.intersection(*pairs_by_seed)),
                      每次两侧所有读法都一致=len(set.intersection(*fixed)))
    print(json.dumps(data,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
