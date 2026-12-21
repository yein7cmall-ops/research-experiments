from sample import here,work,get,lock,sha_file,h,public_files,now
import pyarrow.parquet as pq
def run():
    for manifest in [get(here/'commit.json')['data'],get(here/'calibration_lock.json')]:
        for k,s in manifest.items():assert sha_file(here/k)==s
    sheet=get(here/'unlabelled.json');idx=get(here/'source_index.json')
    prior={x['id']:x for x in get(work/'round16/blind/final_new.json')}
    inputs={x['id']:x for x in get(here/'memory_inputs.json')}
    result={}
    for part in ('test','validation'):
        files,source=public_files(part);tables={}
        for lang,p in files.items():
            t=pq.read_table(p)
            assert getmeta(t)==['entailment','neutral','contradiction']
            tables[lang]=t.to_pydict()
        for k,s in idx.items():
            if s.get('part')!=part:continue
            row=s['row'];y=tables['zh']['label'][row];assert y==tables['en']['label'][row]
            q=dict(e=tables[s['e']]['premise'][row].strip(),h=tables[s['h']]['hypothesis'][row].strip(),lang=s['h'])
            assert q==sheet[k] and h(q)==s['fingerprint']
            result[k]=dict(gold='TUF'[y],part=part,group='N'+part+str(row),direction=s['e']+'-'+s['h'])
    for k,ref in idx.items():
        if 'old' not in ref:continue
        x=prior[ref['old']]
        assert all(x[field]==inputs[k][field] for field in ['target','other','lang','claim','sentences'])
        result[k]=dict(gold=x['gold'],group=x['group'],kind=x['kind'],original=x['id'])
    assert len(result)==216
    if not (here/'reveal.json').exists():lock(here/'reveal.json',dict(utc=now(),answers=sha_file(here/'commit.json'),local=sha_file(here/'calibration_lock.json'),gold=lock(here/'gold.json',result)))
    else:assert get(here/'gold.json')==result
    print('Verified 216 labels against saved sources.',sha_file(here/'gold.json'))
def getmeta(t):return __import__('json').loads(t.schema.metadata[b'huggingface'])['info']['features']['label']['names']
if __name__=='__main__':run()
