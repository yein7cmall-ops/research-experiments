"""Download fixed non-executable model inputs only. Pin revision before downloads and verify content hashes."""
import hashlib,json,sys,time
from pathlib import Path
from urllib.request import Request,urlopen
from extract import ROOT,stable,get,sha
model='BAAI/bge-small-en-v1.5'
files=['config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','vocab.txt','model.safetensors']
repo='https://huggingface.co/'
def http(url,start=0):
    headers={'User-Agent':'memory-diagnostic/1.0','Accept-Encoding':'identity'}
    if start:headers['Range']='bytes=%d-'%start
    return urlopen(Request(url,headers=headers),timeout=65)
def check(path,meta):
    if path.stat().st_size!=meta['size']:return False
    if 'lfs' in meta:return sha(path)==meta['lfs']['sha256']
    return hashlib.sha1(('blob '+str(meta['size'])+'\x00').encode()+path.read_bytes()).hexdigest()==meta['blobId']
def run():
    target=ROOT/'encoder';target.mkdir(exist_ok=True)
    spec=ROOT/'encoder_lock.json'
    if not spec.exists():
        for attempt in range(5):
            try:
                with http(repo+'api/models/'+model+'?blobs=true') as r:x=json.load(r)
                assert x['id'].lower()==model.lower() and len(x['sha'])==40
                items={z['rfilename']:z for z in x['siblings'] if z['rfilename'] in files}
                assert set(items)==set(files)
                stable(spec,dict(model=model,revision=x['sha'],files=items));break
            except Exception as e:
                print(type(e).__name__);time.sleep(2+attempt)
    x=get(spec)
    assert x['model']==model and sorted(x['files'])==sorted(files)
    print(x['revision'])
    for f in files:
        path=target/f;row=x['files'][f]
        for attempt in range(10):
            if path.exists() and check(path,row):break
            pos=path.stat().st_size if path.exists() else 0
            if pos>=row['size']:raise ValueError('unexpected file hash '+f)
            try:
                url=repo+model+'/resolve/'+x['revision']+'/'+f+'?download=true'
                with http(url,pos) as res:
                    if pos and (res.status!=206 or not res.headers.get('Content-Range','').startswith('bytes %d-'%pos)):raise IOError('resume failed')
                    with path.open('ab') as out:
                        while chunk:=res.read(262144):
                            out.write(chunk)
                            if out.tell()//(10<<20)!=(out.tell()-len(chunk))//(10<<20):print(f,out.tell())
            except Exception as e:
                print(type(e).__name__,str(e).split('?')[0][:90]);time.sleep(3+attempt)
        assert check(path,row),f
        print(f,'verified',row['size'])
if __name__=='__main__':run()
