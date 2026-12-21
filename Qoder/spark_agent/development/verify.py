"""Offline replay: py -3.12 -B -S -X utf8 development/verify.py. Requires Node 24.
The offline consult test uses frozen GPU responses; it does not rerun the teacher.
"""
import concurrent.futures as futures
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import replay as versions

ROOT=Path(__file__).resolve().parent
STUDIES='feedback consult inquiry discover retest explain meta safeguard transfer_test recursive_test timing dispositions_test binding age_cross value_test retention_test credit_test integrated'.split()
def sha(name):return hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
def data(name):return json.loads((ROOT/name).read_bytes())
def require(ok,name):
    if not ok:raise ValueError(name)
def replay(task):
    name,cmd,cwd=task
    result=sp.run(cmd,cwd=cwd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=350)
    if result.returncode:raise RuntimeError(name+': '+result.stdout.decode('utf-8','replace')[-1400:])
    return name

def main():
    variants=['integrated_'+key for key in ('slow','value','domain','gain')]
    current=['causal_growth','field_trial','cross_method']
    for key in STUDIES+variants:
        for name,digest in versions.pins(key).items():versions.source(name,digest)
    for key in current:
        for name,digest in versions.pins(key).items():require(sha(name)==digest,key+': '+name)
    require(data('consult_results.json')['modelHash']==sha('teacher_output.json'),'different teacher output')
    require(set(data('teacher_output.json')['prob_an'])==set(data('questions.json')),'incomplete advice')
    print(len(STUDIES)+len(variants)+len(current),'plans with verified inputs. Offline teacher responses; no board access.',flush=True)
    py=[sys.executable,'-B','-S','-X','utf8']
    with versions.isolated('integrated',previous=True) as legacy:
        for key in STUDIES:
            for name,digest in versions.pins(key).items():require(versions.digest(legacy/name)==digest,key+': '+name)
        tasks=[(s,['node',s+'.cjs'],legacy) for s in STUDIES]
        tasks.extend((s,py+['replay.py',s],ROOT) for s in variants)
        tasks.extend([('separate Python feedback replay',py+['check_feedback.py'],legacy),('snapshots',['node','check_resident.cjs'],legacy),('v2 snapshots',['node','check_resident_v2.cjs'],ROOT),('current tests',['node','--test',*[p.name for p in sorted(ROOT.glob('test_*.cjs'))]],ROOT),('legacy tests',['node','--test','test_core.cjs','test_credit.cjs','test_english.cjs','test_references.cjs','test_vault.cjs','test_inquiry_world.cjs','test_desk.cjs'],legacy),('standalone HTML',['node','build.cjs','--check'],legacy)])
        tasks.extend((s,['node',s+'.cjs'],ROOT) for s in current)
        tasks.extend([('independent growth statistics',py+['check_growth.py'],ROOT),
                      ('v3 histories and interventions',['node','check_cohort.cjs'],ROOT),
                      ('interactive causal experiment',['node','make_lab.cjs','--check'],ROOT),
                      ('versioned offline desk',['node','build.cjs','--check'],ROOT)])
        with futures.ThreadPoolExecutor(4) as pool:
            for fut in futures.as_completed([pool.submit(replay,t) for t in tasks]):print('PASS',fut.result(),flush=True)
    print('Reproducible records only. Research failures retained:', data('recursive_test_results.json')['gates'])
if __name__=='__main__':main()
