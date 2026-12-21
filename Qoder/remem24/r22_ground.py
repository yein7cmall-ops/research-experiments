"""A single output character identifies the joint condition. No per-axis model answers. No feedback or actions on the cloud."""
import itertools,math,sys,json
from collections import Counter
from pathlib import Path
from r21_feedback import J,H,put,key,read,arrange,fields,rows
from r22_rules import degree,cube,trace,restricted,groups,D
from r17_prepare import mk_zip
CODES='ABCDEFGH'

def pairs(menu):
    atoms=set().union(*menu);assert len(atoms)==6 and len(set(menu))==8
    result=set()
    for a in atoms:
        b,=[v for v in atoms if v!=a and all(not {v,a}<=set(c)for c in menu)]
        result.add(tuple(arrange([a,b])))
    assert len(result)==3
    return arrange(result)

def basis(values):
    menu=[tuple(arrange([values[2*j+b] for j,b in enumerate(bits)])) for bits in cube]
    dims=pairs(menu)
    ordered=[tuple(arrange([dims[i][v]for i,v in enumerate(k)])) for k in cube]
    assert set(menu)==set(ordered)
    return dims,ordered

def request(dims,case):
    parts=['按三项条件查表，每项在左、右两种状态中选一种。新描述与原来的用语不同，不要按出现顺序配对。', '各项可选状态：']
    for i,(x,y) in enumerate(dims):parts.append(f'第{i+1}项：左为「{x}」，右为「{y}」')
    parts.append('编码表（按第1项、第2项、第3项）：'+'，'.join(c+'=' + ''.join('左右'[b]for b in k)for c,k in zip(CODES,cube)))
    parts.append('新描述：'+'；'.join(case)+'。\n三项分别对应哪种状态？仅输出编码表中的一个大写字母。')
    return '\n'.join(parts)

def prep():
    inputs={};local=[]
    for i,(author,_,original,rewritten)in enumerate(fields()):
        dims,old=basis(original);bridge=dict(zip(original,rewritten,strict=True));assert pairs(old[::-1])==dims
        for k,row in enumerate(old):
            facts=arrange([bridge[v]for v in row]);s=request(dims,facts);u=key(s);assert u not in inputs;inputs[u]=s
            local.append(dict(mat=i,id=u,state=k,facts=facts,source=author))
    assert len(inputs)==320
    b=J(sorted(inputs.values()));ann=J(local);put(D/'blind.json',b);put(D/'mapping_local.json',ann)
    # Re-use only the tested single-letter reader and replace the alphabet, job path and expected file name.
    worker=Path('r21_reader.py').read_bytes().replace(b"runs/R21",b"runs/R22").replace(b"'XY'",b"'ABCDEFGH'")
    assert worker.count(b'ABCDEFGH')==2 and b"'XY'" not in worker
    put(D/'r22_reader.py',worker);files={'r22_reader.py':worker,'telemetry.py':Path('telemetry.py').read_bytes(),'blind.json':b}
    spec=J(dict(name='R22_grounding_1',source_sha=H(Path('runs/R17/identity/source.json').read_bytes()),deadline=1797624635,n=320,truth=H(ann),files={k:H(v)for k,v in files.items()},
        code={s:H(Path(s).read_bytes())for s in ('r21_feedback.py','r22_rules.py','r22_ground.py')},
        model='Frozen MiniCPM5-15B-A2.5B on AMD, one independent character for the whole triple. No LLM calls while choosing interventions or evaluating rule consequences.',
        activity='Unordered base menu learned by mutual exclusion; no latent coordinates, polarity or action maps given to the text reader. Reused R21 materials, not new. Ask up to 6 for deterministic rules depending on <=2 of 3 Boolean variables. Unrestricted actions not identified. Exact simulation; actions stay local.',
        primary='All remaining unqueried action outcomes correct. 30 exact two-factor rules per material, including output complements, 40 effective units. Compare to exhaustive bijective lexical alignment and simple aggregate text cosine with the identical planner, not simple single factor. No independence for repeats. Secondary state ID, false changes on reworded support, cost and reliability.',
        pass_if='>=90% all held outcomes and positive lower simultaneous 95% vs both lexical controls, bootstrap material stratified by 4 sources, 20000 resamples seed 2222. No claim of SOTA; no public tests.'))
    put(D/'spec.json',spec);files['spec.json']=spec;payload=mk_zip(files);put(D/'blind22.zip',payload);print('R22',len(payload),H(payload),H(spec))
if __name__=='__main__':prep()
