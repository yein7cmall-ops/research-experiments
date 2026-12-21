"""Replay a pinned experiment, without replacing the live runtime or editing any lock."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def digest(src):
    return sha256(src.read_bytes()).hexdigest()


def pins(name):
    if not re.fullmatch('[a-z][a-z_0-9]*', name):
        raise ValueError(name)
    plan = ROOT / (name + '_plan.json')
    result = ROOT / (name + '_results.json')
    if json.loads(result.read_bytes())['plan'] != digest(plan):
        raise ValueError('Result does not match plan: ' + name)
    return json.loads(plan.read_bytes())['pins']


def source(name, sha):
    if not (re.fullmatch(r'[a-z0-9_]+\.(?:c?js|json|py)', name) or name == '../neuro/circuit.js'):
        raise ValueError(name)
    if not re.fullmatch('[a-f0-9]{64}', sha):
        raise ValueError('invalid fingerprint')
    original = ROOT / name
    if original.is_file() and digest(original) == sha:
        return original
    if name in ('resident.js', 'credit.js', 'student.js'):
        archived = ROOT / 'revisions' / (sha + '-' + name)
        if archived.is_file() and digest(archived) == sha:
            return archived
    raise ValueError('Missing verified source: ' + name + ' ' + sha)


@contextmanager
def isolated(name, previous=False):
    """Select bytes by historical plan only. Old studies keep their own hash assertions."""
    inputs = pins(name)
    with tempfile.TemporaryDirectory(prefix='spark-replay-') as temp:
        work = Path(temp) / 'development'
        work.mkdir()
        (work.parent / 'neuro').mkdir()
        if previous:
            for p in ROOT.iterdir():
                if p.is_file() and p.suffix in ('.py', '.js', '.cjs', '.html', '.json', '.tpl'):
                    shutil.copyfile(p, work / p.name)
            for arm in ('subject', 'altered', 'repeat', 'teacher'):
                shutil.copytree(ROOT / ('state_' + arm), work / ('state_' + arm))
        else:
            for suffix in ('_plan.json', '_results.json'):
                shutil.copyfile(ROOT / (name + suffix), work / (name + suffix))
        for filename, sha in inputs.items():
            shutil.copyfile(source(filename, sha), work / filename)
            if digest(work / filename) != sha:
                raise ValueError('Copied file differs: ' + filename)
        yield work


def run(name):
    if name not in ('integrated_slow', 'integrated_domain', 'integrated_value', 'integrated_gain'):
        raise ValueError('Historical variant not registered: ' + name)
    with isolated(name) as work:
        subprocess.run(['node', name + '.cjs'], cwd=work, check=True, timeout=250)
        result = name + '_results.json'
        if digest(work / result) != digest(ROOT / result):
            raise ValueError('Replay result differs: ' + name)


if __name__ == '__main__':
    run(sys.argv[1])
