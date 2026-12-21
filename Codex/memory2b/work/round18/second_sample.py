from extract import get,sha,stable,ROOT
import sys,json,gzip,hashlib
sys.path.append(str(ROOT.parent/'round17'))
from sample import old,work,public_files,norm,h
import pyarrow.parquet as pq
def sample_rows():
    known=get(work/'round17/source_index.json')
    used=set();skip={(x['part'],x['row']) for x in known.values() if 'part' in x}
    files=[old/'data'/(t+'.jsonl.gz') for t in ('public_fit','public_dev','public_test','local_fit','local_dev')]
    files+=[old/'third/data'/(t+'.jsonl.gz') for t in ('training','xnli','observed','previous')]+[work/(t+'.jsonl.gz') for t in ('test','validation')]
    for p in files:
        with gzip.open(p,'rt',encoding='utf8') as f:
            for row in f:
                x=json.loads(row);used.update(norm(x[k]) for k in ('h','e'))
    out=[];index={};existing=get(ROOT/'x_index.json');taken={(x['part'],x['row']) for x in existing.values()}
    skip.update(taken)
    for part in ('test','validation'):
        paths,meta=public_files(part)
        tables={l:pq.read_table(p,columns=['premise','hypothesis']).to_pydict() for l,p in paths.items()}
        n=len(tables['en']['premise']);assert n==len(tables['zh']['premise'])
        def texts(i):return {norm(tables[l][c][i]) for l in ('zh','en') for c in ('premise','hypothesis')}
        for f,i in skip:
            if f==part:used.update(texts(i))
        for i in sorted(range(n),key=lambda j:h('rsi-gate-18a',part,j)):
            keys=texts(i)
            if '' in keys or keys&used:continue
            used.update(keys);j=len(out);eL,hL=('zz','ee','ze','ez')[j%4]
            lang={'e':'en','z':'zh'};el=lang[eL];hl=lang[hL]
            e=tables[el]['premise'][i].strip();claim=tables[hl]['hypothesis'][i].strip()
            a,b=('松竹档案','青瓷档案') if hl=='zh' else ('Juniper record','Orchid record')
            if int(h('a',part,i),16)%2:a,b=b,a
            sep='：' if hl=='zh' else ': '
            ss=[a+sep+e,b+sep+claim]
            if int(h('b',part,i),16)%2:ss.reverse()
            uid='B%03d'%(j+1)
            q=dict(lang=hl,target=a,other=b,claim=a+sep+claim,sentences=ss)
            bare=dict(lang=hl,target=a,other='',claim=claim,sentences=[e])
            record=dict(id=uid,q=q,bare=bare)
            index[uid]=dict(part=part,row=i,el=el,hl=hl,hash=h(record))
            out.append(record)
            if len(out)==480:break
        print('selected',part,len(out))
        if len(out)==480:break
    assert len(out)>=1
    manifest=dict(input=stable(ROOT/'x2_input.json',out),index=stable(ROOT/'x2_index.json',index),
       plan=sha(ROOT/'cycle2_plan.json'),source=meta,previous=sha(ROOT/'x_index.json'),code=sha(__file__),freeze=sha(ROOT/'write_freeze.json'),
       excluded={str(i):sha(p) for i,p in enumerate(files)},n=len(out))
    stable(ROOT/'x2_manifest.json',manifest)
if __name__=='__main__':sample_rows()
