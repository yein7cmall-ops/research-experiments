"""Download only pinned public data and grammar to the experiment's work directory."""
import argparse
import hashlib
from pathlib import Path
from urllib.request import Request, urlopen

from bemula_plan import DATA, PIN, FILES, sha
from meme_engine import PINS
from meme_eval import BENCH
from meme_stress import PINS as STRESS


RELEASE="7d02962893e7274cd76405b537516ecb824dfc9f"
GRAMMAR="c34f44be3a99078e9fb2afeb355abd6325083333"


def sources():
    repo="https://raw.githubusercontent.com/Nboxff/bemula-benchmark/"+PIN+"/"
    for name,checksum in FILES.items():
        yield "bemula_data_full_"+name+".jsonl",repo+"data/full/"+name+".jsonl",checksum
    yield "bemula_judge.py",repo+"bemula/eval/judge.py","c520a2f66df86d7de8153c3d74bff38e71a79b65d215b957e5d12523b1712312"
    yield "bemula_bemula_eval_runner.py",repo+"bemula/eval/runner.py","8b087a0603c10741e810b14896bb75f00d34073af0c5aea95cfb0bf6194e4f1a"
    yield "bemula_bemula_eval_metrics.py",repo+"bemula/eval/metrics.py","7361a87a07aa3979acfa1fbfeec516412d85c5cfc6179acb2ebd64cc67dcbe7b"
    hf="https://huggingface.co/datasets/meme-benchmark/MEME/resolve/"+RELEASE+"/"
    for name,checksum in {"nofiller":BENCH,**STRESS}.items():
        file="meme_"+name+".json"
        yield file,hf+file,checksum
    repo="https://raw.githubusercontent.com/SeokwonJung-Jay/MEME-public/"+GRAMMAR+"/"
    for name,checksum in PINS.items():
        file=name.removeprefix("meme_data_").replace("dependency_maps_","dependency_maps/",1)
        yield name,repo+"data/"+file,checksum
    yield "meme_eval_judge.py",repo+"eval/judge.py","4d19e4a8acc4f3143ace3b5933aeeb92a91e019d57cd0bba42c3bcba7c91a218"


def run(root,verify):
    if not verify:
        root.mkdir(parents=True,exist_ok=True)
    for name,url,expected in sources():
        target=root/name
        if not target.exists() and not verify:
            req=Request(url,headers={"User-Agent":"MemoryConsistency-local-evaluation"})
            with urlopen(req,timeout=180) as response:
                body=response.read()
            if hashlib.sha256(body).hexdigest()!=expected:
                raise ValueError("Downloaded content does not match release: "+name)
            with target.open("xb") as f:
                f.write(body)
        if sha(target)!=expected:
            raise ValueError("Local content does not match release: "+name)
        print(name,"verified",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--verify",action="store_true",help="Check local files only. No external request.")
    args=p.parse_args()
    run(args.data,args.verify)
