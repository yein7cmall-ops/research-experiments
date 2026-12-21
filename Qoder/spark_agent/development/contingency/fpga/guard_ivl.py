"""WSL only: run the Icarus 12 compiler backend and simulator entirely in RAM."""
import hashlib, os, subprocess, sys, tarfile
from pathlib import Path

pkg = Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb')
if hashlib.sha256(pkg.read_bytes()).hexdigest() != 'f19394cee05ad526e0eb3873bc6c17a5828f56df17fbe2db40cb66513a2d4667':
    raise ValueError('wrong Icarus package')

def ram(data):
    fd = os.memfd_create('guard')
    if os.write(fd, data) != len(data):
        raise IOError('short write')
    return f'/proc/{os.getpid()}/fd/{fd}'

bins = {}
with subprocess.Popen(['dpkg-deb','--fsys-tarfile',pkg], stdout=subprocess.PIPE) as p:
    with tarfile.open(fileobj=p.stdout,mode='r|') as archive:
        for item in archive:
            name = Path(item.name).name
            if item.isfile() and name in ('ivl','vvp','vvp.tgt','system.vpi'):
                bins[name] = ram(archive.extractfile(item).read())
    if p.wait():
        raise ValueError('package extraction failed')
out = ram(b'')
conf = ram(f'''generation:2012
root:guard_tb
out:{out}
functor:cprop
functor:nodangle
flag:DLL={bins['vvp.tgt']}
flag:VVP_EXECUTABLE={bins['vvp']}
'''.encode())
rtl = b'\n'.join(Path(f'{n}.v').read_bytes() for n in ('counter','hh_latency','growth'))
subprocess.run([bins['ivl'],'-C',conf,'-'],input=rtl+b'\n'+sys.stdin.buffer.read(),check=True)
subprocess.run([bins['vvp'],'-m',bins['system.vpi'],out],check=True)
