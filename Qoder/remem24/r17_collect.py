"""Recover data from Jupyter display output saved through Qoder; check partial prefix, seal and model identity."""
import base64,io,sys,zipfile,re,json
from pathlib import Path
from r17_engine import H,read,put,J

D=Path('runs/R17')

def archive(path,digest):
    b=base64.b64decode(read(path)['encoded'],validate=True);assert H(b)==digest
    with zipfile.ZipFile(io.BytesIO(b))as z:
        assert len(z.namelist())==len(set(z.namelist())) and sum(i.file_size for i in z.infolist())<16000000
        assert all(re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]+',n) for n in z.namelist())
        return {k:z.read(k) for k in z.namelist()}

def main():
    ident=archive(D/'amd_identity17.json','756e15cc8a26299d7a7d595e1d74d1eed1051b67ba9967d3d6c1eba9a6c86617');assert set(ident)=={'source.json','mini_probe.py','smoke.log'}
    d=D/'identity';d.mkdir(exist_ok=True)
    for k,v in ident.items():put(d/k,v)
    raw=json.loads(ident['source.json']);assert sum(v['Size']for v in raw.values())==30017957527
    parts=archive(D/'amd_partial17.json','0d01b4cc1e6205351e72fa6d55a76975236711c37ee3bf9f591a274760ff1057')
    common={k:v for k,v in parts.items() if k.startswith('part') or k=='lock.json'};assert H(ident['source.json'])==json.loads(common['lock.json'])['weights']
    if len(sys.argv)==1:print('verified partial',len(common)-1,'chunks');return
    results=archive(D/'amd_final17.json',sys.argv[1]);assert all(results[k]==v for k,v in common.items())
    seal=json.loads(results['seal.json']);assert H(results['lock.json'])==seal['lock'] and len(seal['parts'])>len(common)-1
    assert 'COMPLETE 6552 '+H(results['seal.json']) in results['r17.log'].decode()
    for j,h in enumerate(seal['parts']):assert H(results[f'part{j:05}.json'])==h
    assert all(len(x['gpus'])<=1 and all(g['id']=='card1' for g in x['gpus'])for x in map(json.loads,results['device.jsonl'].splitlines()))
    d=D/'amd15';d.mkdir(exist_ok=True)
    for k,v in results.items():put(d/k,v)
    put(d/'transfer.json',J({'final':sys.argv[1],'verified_prefix':len(common)-1,'seal':H(results['seal.json'])}))
    print('matched prefix',len(common)-1,'complete',len(seal['parts']),seal['n'])

if __name__=='__main__':main()
