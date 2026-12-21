"""In a fresh research copy, run the complete study with local MiniCPM weights."""
from agent.common import *
import subprocess
def cli(*args):
    if (OUT/'STOP').exists():raise InterruptedError('stop requested')
    subprocess.run([sys.executable,'-B','-u',*map(str,args)],cwd=ROOT,check=True)
def main(model):
    if (ROOT/'SHA256SUMS.txt').exists():raise RuntimeError('Use a fresh, unsealed copy. See README.md')
    cli('challenge.py');cli('composition.py')
    cli('reader.py',model,'development');cli('govern.py')
    cli('reader.py',model,'transfer','regression','challenge')
    cli('features.py',model,'train','development');cli('adapt.py')
    cli('features.py',model,'transfer','regression','challenge');cli('evaluate.py')
    cli('live.py',model)
    cli('cell_feature.py',model,'train','development');cli('cell.py')
    cli('cell_feature.py',model,'transfer','regression','challenge','composition')
    from cell import fit,select,store,candidates,CELL,write
    from cell_audit import audit
    fitted=fit();cfg=select(fitted);hashes={}
    for part in ('transfer','regression','challenge','composition'):
        hashes[part]=store(part,candidates(part,fitted,{cfg['mini'],cfg['main'],cfg['character']}))
    write(CELL/'sealed.json',dict(policy=sha(CELL/'choice.json'),hashes=hashes));audit()
    cli('upstream_runner.py');cli('opportunity.py');cli('gate.py')
if __name__=='__main__':
    if not __debug__:raise ValueError('assertions required')
    main(Path(sys.argv[1]).resolve(strict=True))
