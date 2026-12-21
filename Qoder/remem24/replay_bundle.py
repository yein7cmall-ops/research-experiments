"""离线复算：解压后在本文件所在目录运行 py -3.12 -B replay_bundle.py。只重放已提交动作，不调用模型。"""
import hashlib, json, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_archive():
    inventory = ROOT / 'inventory.json'
    if inventory.exists():
        for name, sha in json.loads(inventory.read_bytes()).items():
            if digest(ROOT/name) != sha:
                raise ValueError('archive has changed: '+name)
    pins = {'measure01/results.json':'f0e6392658f70ef2238e968c0ea8cce5b53a5bb79b7eeed7a8f98662995af5b6',
            'measure02/locked.json':'51a3ad115211b0144fa519922be91e4c4b9035e4a1181eaacf660b1bf920a8e3',
            'measure02/results.json':'e000bd2292f2bfb1648f20d1fb7718e9959ed27dd404e39dc6a8f8aa8fc52917',
            'measure03/lock.json':'2309458c61c163362b025fd37da66006f3ae3675b186137daa07a688f97b643d',
            'measure03/results.json':'91d6577ed5ee3663afabe4ac295f78a018411fd8a70062d1b297750bcaedc757'}
    for name, sha in pins.items():
        if digest(ROOT/name) != sha:
            raise ValueError('pin mismatch: '+name)


def run():
    check_archive()
    jobs=[(1,['-m','unittest','test_judge']), (1,['run.py']), (2,['-m','unittest','checks']),
          (2,['study.py','score']), (2,['sensitivity.py']), (3,['verify.py','score'])]
    for stage,args in jobs:
        proc = subprocess.run([sys.executable,'-X','utf8','-B','-S',*args], cwd=ROOT/f'measure0{stage}',
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf8',timeout=30)
        if proc.returncode:
            print(proc.stdout);raise RuntimeError(args)
        print('OK',stage,*args)
    check_archive()
    print('Replay verified. Saved actions only; no live inference.')


if __name__=='__main__':run()
