"""Default S-001 entry point: simulate and render a validated 2D episode."""
from pathlib import Path
import argparse, json
if __package__:
    from .tools_v2.check import collect
    from .tools_v2 import workshop
    from .replay import render
else:
    from tools_v2.check import collect
    from tools_v2 import workshop
    from replay import render

ROOT=Path(__file__).resolve().parent

def simulate(seed=31001,n=32,steps=240,**kwargs):
    return workshop.simulate(seed,1,n,steps,**kwargs)

def run():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=31001)
    cli.add_argument('--people',type=int,default=32,choices=range(1,97),metavar='1..96')
    cli.add_argument('--steps',type=int,default=240,choices=range(3,2049),metavar='3..2048')
    cli.add_argument('--wind',action='store_true')
    args=cli.parse_args()
    if args.people*args.steps>32768:cli.error('Recorded episode exceeds memory budget; reduce steps or people.')
    result,episode=collect(args.seed,args.people,args.steps,args.wind)
    html=render(episode)
    for file,content in [('episode.json.gz',episode),('local_results.json',json.dumps(result,indent=2).encode()),('S-001.html',html)]:
        path=ROOT/file
        tmp=path.with_suffix(path.suffix+'.part');tmp.write_bytes(content);tmp.replace(path)
    print(ROOT/'S-001.html',result['sha'],result['checks']['open'])

if __name__=='__main__':run()
