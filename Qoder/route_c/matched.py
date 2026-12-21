"""Secondary paired control for the order effect. Same 24 neutral exposures, only their order changes."""
from pathlib import Path
import json,sys,time,concurrent.futures,tempfile,subprocess,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from phase_panel import ROOT, SRC, checker, sha as sha_bytes, source, audit

def sha(value):
    return sha_bytes(value.read_bytes() if isinstance(value,Path) else value)
P=ROOT/'results/phase-1797851104607699968'

def main():
    assert sha(P/'design.json')=='670e0d3940dc9386fe71e0c0f491ebc44f2fa645b1afc3c08374201e9ef48060'
    assert sha(P/'records.jsonl')=='0efd667c7d11fd762f8ad16d1813a96778ec89a1e4a529c95272e27f452aa18c'
    design=json.loads((P/'design.json').read_bytes());assert sha(Path(__file__).with_name('phase_panel.py'))==design['code']
    assert sha(Path(checker.__file__))==design['checker']
    old={r['id']:r for r in map(json.loads,(P/'records.jsonl').read_bytes().splitlines())}
    files={n:(SRC/n).read_bytes() for n in design['sources']};assert all(sha(v)==design['sources'][n] for n,v in files.items())
    top=checker.TOPS[1];base=files[top+'.sv'].decode('ascii');benches={};spec=[]
    for r in design['trials']:
        if r['layout']!='permuted':continue
        s=source(base,r['seed'],'permuted');assert sha(s.encode())==r['bench']
        events=re.findall(r"^   show_edge\(16'h(....),16'h\1\);$",s,re.M);assert len(set(events))==24
        active='9999 00f0 6666 000f 333c 0f00 ccc3 f000'.split();order=active+sorted(set(events)-set(active));assert sorted(order)==sorted(events)
        def render(x):return ''.join(f"   show_edge(16'h{c},16'h{c});\n" for c in x)
        assert s.count(render(events))==1
        tb=s.replace(render(events),render(order));checker.screen(tb.encode());benches[r['id']]=tb
        spec.append(dict(id=r['id'],seed=r['seed'],phase=r['phase'],permuted=events,matched=order,tb_sha=sha(tb.encode())))
    assert len(spec)==16
    out=ROOT/'results'/('matched-'+str(time.time_ns()));out.mkdir();print(out,flush=True)
    def save(n,v):(out/n).write_text(json.dumps(v,indent=2),encoding='utf8')
    save('plan.json',dict(kind='post-hoc matched exposure diagnostic only',source=sha(Path(__file__)),prior=sha(P/'design.json'),pairs=spec))
    tool=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes();assert sha(tool)==checker.PACKAGE
    with tempfile.TemporaryDirectory(prefix='order-control-',dir='/tmp') as tmp:
        tmp=Path(tmp);(tmp/'tool.deb').write_bytes(tool);subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=tmp,check=True)
        lib=tmp/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=tmp/'tool/usr/bin'
        def run(r):
            name=r['id'];d=tmp/name;d.mkdir();assert not (ROOT/'STOP').exists()
            names=[*checker.OLD,'route_c_bridge.sv','route_c_loop.sv']
            for n in names:(d/n).write_bytes(files[n])
            (d/'test.sv').write_text(benches[name],encoding='ascii');assert sha(d/'test.sv')==r['tb_sha']
            for cmd in ([bin/'iverilog','-g2012','-B',lib,'-s',top,'-o','test.vvp',*names,'test.sv'],[bin/'vvp','-M',lib,'test.vvp']):
                p=subprocess.run(cmd,cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=120)
                (out/(name+'.log')).write_bytes(p.stdout+p.stderr);assert not p.returncode and not p.stderr,(name,p.stderr[:300])
            # Only normalize the Icarus-generated file name in the end-of-simulation message.
            raw=p.stdout.decode('ascii').replace('test.sv:',top+'.sv:');bridge=(P/'bridge.log').read_text()
            a=audit(raw,bridge,r['phase']);assert sha(P/(name+'.log'))==old[name]['trace']
            b=audit((P/(name+'.log')).read_text(),bridge,r['phase'])
            assert all(old[name][k]==v for k,v in b.items())
            return dict(id=name,raw=sha(out/(name+'.log')),prior=old[name]['trace'],ordered=a,permuted=b)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:rows=list(pool.map(run,spec))
    good=lambda r,k:int(r[k]['strict'] and r[k]['reverse'])
    summary={k:sum(good(r,k) for r in rows) for k in ('ordered','permuted')}
    summary['only_ordered']=[r['id'] for r in rows if good(r,'ordered')>good(r,'permuted')]
    summary['only_permuted']=[r['id'] for r in rows if good(r,'ordered')<good(r,'permuted')]
    save('summary.json',dict(scope='matched order; RTL only',hardware_frames=0,plan=sha(out/'plan.json'),total=len(rows),counts=summary,rows=rows));print(summary)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    main()
