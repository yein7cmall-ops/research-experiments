"""Recover the locked R24 worker and apply only the two Transformers 5.27 crop API changes.
Keep the previous outputs and frozen 2B implementation; make a distinct AMD lock before running.
"""
from pathlib import Path
import io,zipfile,lzma,hashlib,json


def install(old,dest):
    def h(b):return hashlib.sha256(b).hexdigest()
    def put(p,b):
        if p.exists():assert p.read_bytes()==b,p
        else:
            with p.open('xb')as f:f.write(b)
    prior=(old/'spec.json').read_bytes();assert h(prior)=='934ed753d6668160c55f744a7954ac90deea2259a62b1f9774ee91b23196ea58'
    spec=json.loads(prior);dest.mkdir(exist_ok=True);(dest/'data').mkdir(exist_ok=True)
    for k,expected in spec['files'].items():
        data=(old/k).read_bytes();assert h(data)==expected,k
        if k=='r24_reader.py':
            assert data.count(b'.crop(len(prefix))')==2
            data=data.replace(b'cache.crop(len(prefix))',b'cache.crop(-len(suffix))').replace(b'c0.crop(len(prefix))',b'c0.crop(-len(s1))')
            assert data.count(b'.crop(-len(')==2
            spec['files'][k]=h(data)
        put(dest/k,data)
    for r in json.loads((old/'queue.json').read_bytes()):
        b=(old/'data'/(r['history']+'.json')).read_bytes();assert h(b)==r['history']
        put(dest/'data'/(h(b)+'.json'),b)
    spec.update(name='R24c',parent=h(prior),change='HF 5.27 crop: remove the exact suffix token count in preflight and in every continuation. Other settings frozen.')
    body=(json.dumps(spec,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode();put(dest/'spec.json',body)
    print(h(body),spec['files']['r24_reader.py'])

if __name__=='__main__':
    src=Path('runs/R24');dst=Path('runs/R24c')
    blob=(src/'blind24.zip').read_bytes();assert hashlib.sha256(blob).hexdigest()=='91f007aab69d933f349e06d5f2b93af46f1964d1cc13da5cf98c334ee1bd2296'
    original=zipfile.ZipFile(io.BytesIO(lzma.decompress(zipfile.ZipFile(io.BytesIO(blob)).read('public.xz'))))
    for k in ('r24_reader.py','telemetry.py'):
        p=src/k
        if not p.exists():
            with p.open('xb')as f:f.write(original.read(k))
    install(src,dst);assert Path('r24_reader.py').read_bytes()==(dst/'r24_reader.py').read_bytes()
