from pathlib import Path
import hashlib, gzip, json, re, sys, unicodedata, datetime
here=Path(__file__).resolve().parent
work=here.parent
old=(work/'../../../2026-12-12/mimoai-v3-20-agent-12-28/work/renew').resolve()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def sha_file(p):return sha(p.read_bytes())
def h(*v):return sha(json.dumps(v,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode())
def get(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def lock(p,data):
    blob=json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True).encode('utf8')
    if p.exists():assert p.read_bytes()==blob,p
    else:
        with p.open('xb') as f:f.write(blob)
    return sha(blob)
def norm(s):return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',s).casefold())
def public_files(part='test'):
    p=old/'data/public';meta=get(p/'source.json');paths={l:p/(l+'_'+part+'.parquet') for l in ['zh','en']}
    for l,u in paths.items():assert sha_file(u)==meta['sha256'][l+'/'+part]
    return paths,meta
def build():
    import pyarrow.parquet as pq
    seed='external-review-20261215-v1'
    exclude=[old/'data'/(t+'.jsonl.gz') for t in ('public_fit','public_dev','public_test','local_fit','local_dev')]
    exclude+=[old/'third/data'/(t+'.jsonl.gz') for t in ('training','xnli','observed','previous')]
    exclude+=[work/(t+'.jsonl.gz') for t in ('test','validation')]
    used=set()
    for p in exclude:
        with gzip.open(p,'rt',encoding='utf8') as f:
            for raw in f:
                x=json.loads(raw);used.update(norm(x[k]) for k in ('h','e'))
    all_rows=[];index={};questions={}
    for part in ('test','validation'):
      paths,meta=public_files(part)
      # The label column is deliberately not read here.
      tables={l:pq.read_table(p,columns=['premise','hypothesis']).to_pydict() for l,p in paths.items()}
      assert len(tables['zh']['premise'])==len(tables['en']['premise'])
      for i in sorted(range(len(tables['en']['premise'])),key=lambda j:h(seed,part,j)):
        strings={norm(tables[l][c][i]) for l in ('zh','en') for c in ('premise','hypothesis')}
        if '' in strings or strings & used:continue
        used.update(strings)
        j=len(all_rows);el,hl=[('zh','zh'),('en','en'),('zh','en'),('en','zh')][j%4]
        code='N%03d'%(j+1)
        p=dict(e=tables[el]['premise'][i].strip(),h=tables[hl]['hypothesis'][i].strip(),lang=hl)
        all_rows.append(p);questions[code]=p
        index[code]=dict(row=i,part=part,source=meta['repository'],e=el,h=hl,fingerprint=h(p))
        if len(all_rows)==96:break
      print('Cumulative eligible',part,len(all_rows))
      if len(all_rows)==96:break
    assert len(all_rows)==96
    prior=get(work/'round16/blind/requests.json')
    assert len(prior)==120
    for j,(k,q) in enumerate(sorted(prior,key=lambda row:h(seed,'prior',row[0])),1):
        code='M%03d'%j
        p=dict(h=q['claim'],e=(' ' if q['lang']=='en' else '').join(q['sentences']),lang=q['lang'])
        questions[code]=p;index[code]=dict(old=k,fingerprint=h(p))
    lock(here/'unlabelled.json',questions);lock(here/'source_index.json',index)
    manifest=dict(protocol=sha_file(here/'design.json'),sample=sha_file(Path(__file__)),sheets=sha_file(here/'unlabelled.json'),index=sha_file(here/'source_index.json'),seed=seed,
        source=meta,exclude=[dict(name='/'.join(p.parts[-3:]),sha256=sha_file(p)) for p in exclude],old=sha_file(work/'round16/blind/requests.json'))
    lock(here/'selection.json',manifest)
    if not (here/'opened.json').exists():lock(here/'opened.json',dict(time=now(),selected=sha_file(here/'selection.json')))
    print('Prepared 96 new public cases and 120 historical replays. Labels not read.',sha_file(here/'selection.json'))
if __name__=='__main__':build()
