"""Unzip, open the directory and run python -B -S verify_forks.py (Python 3.10+).
No model, internet or credentials. Replays anonymized graph structure only.
Does not test the correctness of the upstream natural-language extraction.
"""
import hashlib
import json
import os
from pathlib import Path
import unittest
from dormancy import demand,verify_distance_law
from fork_demo import distinguish
from test_forks import delayed_index


def main():
    os.chdir(Path(__file__).resolve().parent)
    manifest=json.loads(Path('checksums.json').read_bytes())
    for name,value in manifest.items():
        demand(Path(name).name==name and hashlib.sha256(Path(name).read_bytes()).hexdigest()==value,'invalid '+name)
    data=json.loads(Path('structures.json').read_bytes());logs=[]
    for topology in data['graphs']:
        records=[]
        for i,(op,target) in enumerate(topology):
            e=dict(id=str(i),op=op,scope='object',key='property')
            if op=='set':e['value']='preference'
            if target is not None:e['ref']=str(target)
            records.append(e)
        logs.append(records)
    expected=json.loads(Path('expected.json').read_bytes())
    law=verify_distance_law(logs)
    demand(law==expected['law'],'distance or intervention count mismatch')
    demand(distinguish()==expected['separation'],'partition mismatch')
    costs=[str(delayed_index(4,k)[0]) for k in range(5)]
    demand(costs==['1','7/4','5/2','13/4','4'],'observation timing')
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_forks','test_justification','test_stategraph'])
    if not unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful():raise SystemExit(1)
    print('graphs:',len(logs),'unusable source rows:',data['no_graph'])
    for key,value in law.items():print(key,'distances:',value['counts'],'deduplicated:',value['dedup_counts'])
    print('optimal expected reads, 0..4 expiring:',costs)
    print('PASS: structural replay and acquisition, not benchmark accuracy.')

if __name__=='__main__':main()
