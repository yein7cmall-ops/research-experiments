from extract import ROOT,sha,get,load,stable
import sys,hashlib,gzip,json
sys.path.append(str(ROOT.parent/'round17'))
from sample import public_files,h
import pyarrow.parquet as pq
def main():
    seal=get(ROOT/'x2_sealed.json');manifest=get(ROOT/'x2_manifest.json');idx=get(ROOT/'x2_index.json')
    assert manifest['index']==sha(ROOT/'x2_index.json') and manifest['input']==sha(ROOT/'x2_input.json')
    assert seal['predictions']==hashlib.sha256(gzip.decompress((ROOT/'x2_predictions.json.gz').read_bytes())).hexdigest()
    questions=get(ROOT/'x2_input.json');out={}
    tables={}
    for part in {i['part'] for i in idx.values()}:
        files,_=public_files(part)
        for lang,p in files.items():
            table=pq.read_table(p)
            assert json.loads(table.schema.metadata[b'huggingface'])['info']['features']['label']['names']==['entailment','neutral','contradiction']
            tables[(part,lang)]=table.to_pydict()
    for rec in questions:
        uid=rec['id'];r=idx[uid];f=r['part'];j=r['row'];a=tables[f,r['el']];b=tables[f,r['hl']]
        assert r['hash']==h(rec)
        assert a['premise'][j].strip()==rec['bare']['sentences'][0] and b['hypothesis'][j].strip()==rec['bare']['claim']
        value=a['label'][j];assert value==b['label'][j]
        out[uid]=dict(group=f+str(j),kind=r['el']+'-'+r['hl'],gold=['WRITE','ASK','CANCEL'][value])
    stable(ROOT/'x2_gold.json',out);stable(ROOT/'x2_unseal.json',dict(labels=sha(ROOT/'x2_gold.json'),predictions=seal['predictions'],code=sha(__file__)))
    print('Checked',len(out),'source labels, data alignment and prediction lock.')
if __name__=='__main__':main()
