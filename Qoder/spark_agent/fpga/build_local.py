"""Build in a fresh short ASCII directory. No programmer or device access."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import sys
import json
import prepare_pds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--parent', type=Path, default=Path('C:/temp/spark_200h_2319'))
    parser.add_argument('--shell', type=Path, default=Path('C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe'))
    opts = parser.parse_args()
    root = opts.parent.resolve(strict=True)
    if os.name != 'nt' or not str(root).isascii() or len(str(root)) > 75:
        raise ValueError('Requires Windows and a short existing ASCII working path')
    tool = opts.shell.resolve(strict=True)
    data, meta = prepare_pds.content()
    src = prepare_pds.ROOT / ('pds_src_' + meta['rtl_sha256'][:12])
    if (src / 'spark_top.v').read_bytes() != data:
        raise ValueError('RTL input differs')
    run = Path(tempfile.mkdtemp(prefix='flow_', dir=root))
    print('PDS working directory:', run, flush=True)
    inputs = {}
    for name in ('spark_top.v', 'spark_top.fdc', 'build.tcl'):
        shutil.copyfile(src / name, run / name)
        inputs[name] = sha256((run / name).read_bytes()).hexdigest()
    log = run / 'local_build.log'
    with log.open('xb') as out:
        p = subprocess.run([tool, '-file', 'build.tcl', '-project_name', 'spark200'], cwd=run,
                           stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    lines = log.read_bytes().decode('gb18030', 'replace').splitlines()
    problems = [x for x in lines if x.strip().startswith('E:') or 'failed to check license' in x.lower()]
    completed = [x for x in lines if x.startswith('Executing :') and 'successfully.' in x]
    bits = [f for f in run.rglob('*.sbit') if f.stat().st_size > 0]
    valid = not p.returncode and not problems and 'SPARK_FLOW_FINISHED' in lines and len(bits) == 1
    record = dict(inputs=inputs, exit=p.returncode, errors=problems, completed=completed, candidate=valid,
                  programmed=False, bitstreams=[dict(name=str(f.relative_to(run)), size=f.stat().st_size,
                  sha256=sha256(f.read_bytes()).hexdigest()) for f in bits])
    (run / 'result.json').write_text(json.dumps(record, indent=2), 'utf8')
    print('exit', p.returncode, 'completed', completed[-8:], 'issues', problems[:8], 'candidate', valid, 'bits', record['bitstreams'])
    return 0 if valid else 1


if __name__ == '__main__':
    sys.exit(main())
