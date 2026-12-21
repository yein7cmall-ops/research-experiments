"""Project controlled corpus: three previous bilingual pools, plus an audit split.
Task IDs and target cells are never inserted into classification features.
"""
from .common import *
from collections import Counter
import re
SOURCE_DIR=SOURCE/'scope'
P=ROOT.parent
def extract(dest=SOURCE_DIR):
    groups={'calibration':P/'round2'/'authors','development':P/'round2'/'transfer','transfer':P/'system'/'newset','regression':P/'system'/'holdout'}
    links={}
    for tag,folder in groups.items():
        inputs=rows(folder/'items.jsonl');gold=rows(folder/'gold.jsonl')
        index={r['id']:r for r in gold};assert len(inputs)==len(index)==len(gold)
        xdata=[];ydata=[]
        for item in inputs:
            v=index[item['id']];id=identifier('stable/'+item['text'])
            xdata.append(dict(id=id,text=item['text']))
            ydata.append(dict(id=id,action=v['action'],targets=sorted(v['targets']),lang=v['lang'],cluster=v['cluster'],family=v.get('split','full')))
        assert len(xdata)==len(set(r['id'] for r in xdata))
        a=dest/'inputs'/(tag+'.jsonl');b=dest/'labels'/(tag+'.jsonl')
        write_rows(a,sorted(xdata,key=lambda x:x['id']));write_rows(b,sorted(ydata,key=lambda x:identifier(x['id'])))
        links[tag]=dict(n=len(xdata),hash=sha(a),labels=sha(b),groups=len(set(v['cluster'] for v in ydata)))
    a=rows(P/'system'/'model/training.jsonl')
    write_rows(dest/'templates.jsonl',a)
    save(dest/'source.json',dict(templates=sha(dest/'templates.jsonl'),splits=links))
def questions(split):
    f=SOURCE_DIR/'inputs'/(split+'.jsonl')
    if sha(f)!=read(SOURCE_DIR/'source.json')['splits'][split]['hash']:raise RuntimeError('changed instructions')
    x=rows(f)
    assert all(set(r)=={'id','text'} and r['id']==identifier('stable/'+r['text']) for r in x)
    return x
def labels(split):
    f=SOURCE_DIR/'labels'/(split+'.jsonl')
    assert sha(f)==read(SOURCE_DIR/'source.json')['splits'][split]['labels']
    return {r['id']:r for r in rows(f)}
def language(text):return 'zh' if re.search('[\u4e00-\u9fff]',text) else 'en'
if __name__=='__main__':extract();print(read(SOURCE_DIR/'source.json')['splits'].keys())

