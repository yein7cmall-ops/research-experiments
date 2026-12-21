"""Recompute all R14 archive operations on CPU from cached clause vectors, no model."""
import json,hashlib
from pathlib import Path
from contrast_run import D,ROOT,materials,read,vectors,stimulus,history,controls,check
from contrast_rule import active,relation,nearest,additive,lexical,unrestricted
from contrast_eval import check_grid


def main():
    for k,v in read(ROOT/'checksums.json').items():
        check(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v,'changed file '+k)
    for k,h in read(D/'lock.json')['files'].items():
        if k.endswith('.py') and (ROOT/k).exists():check(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==h,'changed implementation')
    cases,texts=materials();vec=vectors(texts,read(D/'pred_seal.json')['lock']);sim=lambda a,b:float(vec[a]@vec[b]);rows=list(map(json.loads,(D/'predictions.jsonl').read_bytes().splitlines()));check_grid(rows,24)
    for r in rows:
        _,g=cases[r['material']];log=history(g,r['factor'],r['polarity'],r['feedback']);past=active(log,'active',g['field']);q=stimulus(g,r['domain'],*map(int,r['cell']))
        actual=dict(contrast=relation(past,q,sim),lexical=relation(past,q,lexical),nearest=nearest(past,q,sim),ridge=additive(past,q,vec),latest=past[-1][1],flip_latest=next(v for v in g['values'] if v!=past[-1][1]))
        check(r['outputs']==actual,'replay mismatch');check(r['open_text']==unrestricted(past,q,sim),'ambiguous case mismatch')
        check(r['control_errors']==controls(g,log,q,sim),'provenance mismatch')
    print('Replayed all',len(rows),'predictions per method, including held-out combinations and scope checks. No GPU required.')

if __name__=='__main__':main()
