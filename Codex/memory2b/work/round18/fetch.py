"""Fetch authenticated-by-checksum public benchmark. No local data is transmitted."""
from pathlib import Path
from urllib.request import Request,urlopen
import hashlib,time,sys,os
root=Path(__file__).resolve().parent
dst=root/'longmemeval_s_cleaned.part'
url='https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json?download=true'
target=277383467
want='d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442'
for i in range(12):
    at=dst.stat().st_size if dst.exists() else 0
    if at==target:break
    print('continue',i,at,flush=True)
    try:
        req=Request(url,headers={'User-Agent':'curl/8.14.1','Range':'bytes=%s-'%at,'Accept-Encoding':'identity'})
        with urlopen(req,timeout=90) as res:
            print('response',res.status,res.headers.get('Content-Range'),flush=True)
            if res.status==206 and res.headers.get('Content-Range','').startswith('bytes %d-'%at):
                mode='ab'
            elif res.status==200:
                dst=root/'complete_s.json';mode='wb'
            else:raise ValueError('incompatible range')
            with dst.open(mode) as out:
                while chunk:=res.read(256*1024):
                    out.write(chunk)
                    if out.tell()//(10*2**20)!=(out.tell()-len(chunk))//(10*2**20):print(out.tell(),flush=True)
            if dst.stat().st_size==target:break
    except Exception as e:
        print(type(e).__name__,str(e).split('?')[0][:90],flush=True)
        time.sleep(3+i)
assert dst.stat().st_size==target
with dst.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==want
print('success',dst.name)
