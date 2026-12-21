"""离线核验：在任意目录执行 py -3.12 -B verify_all.py。依赖 Node 22+ 和 Python 3.12，不联网。"""
from pathlib import Path
import json, subprocess, sys, hashlib

ROOT=Path(__file__).resolve().parent


def verify():
    if (ROOT/'inventory.json').exists():
        for name,sha in json.loads((ROOT/'inventory.json').read_bytes()).items():
            if Path(name).name != name or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha:
                raise ValueError('inconsistent archive: '+name)
    for args in [ ['node','test_world.cjs'],
                  ['node','--test','--test-reporter=spec','test_exam.cjs','test_core.cjs','test_contrast.cjs'],
                  [sys.executable,'-B','-S','-X','utf8','crosscheck.py'],
                  ['node','build.cjs','--check'],['node','test_view.cjs'],['node','audit.cjs'] ]:
        subprocess.run(args,cwd=ROOT,check=True,timeout=90)
    report=json.loads((ROOT/'audit.json').read_bytes())
    print('Engineering checks passed. Research gate:',report['advance'])


if __name__=='__main__':
    verify()
