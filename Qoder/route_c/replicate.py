"""Engineering robustness diagnostics; never overrides the first fixed trial.
Use WSL Python 3.12 -I -B -X utf8. Does not load or communicate with hardware.
"""
import os,sys,time,subprocess,json,hashlib,tempfile,concurrent.futures,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.resolve()))
from bench import ROOT,SRC,sha,checker
BASE=ROOT/'results/run-1797850613310494140'
ORDER=('original','early','late','mixed')
# All sixteen high nibbles; lower bits match the six-exposure coverage fixture.
# Equal, non-associative pre-exposures for all three recruitment order controls.
# Within each of the 64 cells use all 4 original arms, with no seed replacement.
SEEDS=[0x0555+(i<<12) for i in range(16)]

def transform(text,seed,order):
    assert text.count("16'h1555")==2
    text=text.replace("16'h1555",f"16'h{seed:04x}")
    if order=='original':return text
    codes=[0x9999,0x00f0,0x6666,0x000f,0x333c,0x0f00,0xccc3,0xf000]
    dummy=[x for x in range(1,512) if x.bit_count()==4 and x not in codes][:16]
    # Same set, same number of idle same-state transitions and age sweeps.
    # First/second halves differ by 16 IDs, no truncation or force of neural state.
    seq={'early':codes+dummy,'late':dummy+codes,
         'mixed':codes[::2]+dummy[:12]+codes[1::2]+dummy[12:]}[order]
    assert len(set(seq))==24 and min((a^b).bit_count() for a in seq for b in seq if a!=b)>1
    init=''.join(f"   show_edge(16'h{x:04x},16'h{x:04x});\n" for x in seq)
    marker='   for(j=0;j<6;j=j+1)experience(EXPLORE,A,0);'
    assert text.count(marker)==1 and text.count('dut.bg.observations!==36')==2
    text=text.replace(marker,init+marker).replace('dut.bg.live!==8','dut.bg.live!==24').replace('dut.bg.observations!==36','dut.bg.observations!==84')
    return text

def main():
    if not __debug__:raise RuntimeError('assertions required')
    ref=json.loads((BASE/'summary.json').read_bytes());files={name:(SRC/name).read_bytes() for name in ref['source']}
    assert all(sha(v)==ref['source'][n] for n,v in files.items()) and ref['checker']==sha(Path(checker.__file__).read_bytes())
    pkg=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes();assert sha(pkg)==checker.PACKAGE
    out=ROOT/'results'/('panel-'+str(time.time_ns()));out.mkdir()
    def save(n,x):(out/n).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
    top='route_c_loop_tb';src=files[top+'.sv'].decode('ascii')
    tasks=[(f'{o}-{s:04x}',o,s,transform(src,s,o)) for o in ORDER for s in SEEDS]
    meta=dict(kind='Offline 2-hop circuit diagnostics only; no hardware frames',original=BASE.name,source=ref['source'],script=sha(Path(__file__).read_bytes()),checker=ref['checker'],tool=checker.PACKAGE,
              hypothesis='Original seed fails in exploration. Vary upper seed bits, then separately move recruited cell IDs between time slots. Preserve actions, scoring, weights, episode split and paired intervention.',
              unit='16 fixed phase configurations, not independent task draws; 4 order groups each. Retain errors. Not a generalization estimate.',
              outcomes='Raw pair correctness without explicit exploration; strict non-tie pair; masked specificity check; invalid or failed runs reported separately.',
              trials=[dict(id=n,order=o,seed=s,bench=sha(b.encode('ascii'))) for n,o,s,b in tasks])
    save('design.json',meta);start=time.monotonic();print('locked',out,len(tasks),sha((out/'design.json').read_bytes()),flush=True)
    results=[]
    with tempfile.TemporaryDirectory(prefix='route-c-panel-',dir='/tmp') as tmp:
        tmp=Path(tmp);(tmp/'tool.deb').write_bytes(pkg);subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=tmp,check=True,timeout=10)
        lib=tmp/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=tmp/'tool/usr/bin'
        def build(work,module,names):
            for cmd in ([bin/'iverilog','-g2012','-B',lib,'-s',module,'-o','test.vvp',*names],[bin/'vvp','-M',lib,'test.vvp']):
                p=subprocess.run(cmd,cwd=work,stdin=subprocess.DEVNULL,capture_output=True,timeout=125)
                if p.returncode or p.stderr:raise RuntimeError((p.stderr+p.stdout).decode(errors='replace')[-1500:])
            return p.stdout.decode('ascii')
        for name,raw in files.items():(tmp/name).write_bytes(raw)
        bridge=checker.TOPS[0];common=[*checker.OLD,'route_c_bridge.sv']
        link=build(tmp,bridge,common+[bridge+'.sv']);(out/'bridge.log').write_text(link)
        def one(task):
            name,order,seed,tb=task;d=tmp/name;d.mkdir();row=dict(id=name,order=order,seed=seed,ok=False)
            try:
                if (ROOT/'STOP').exists():raise InterruptedError('STOP')
                for n in common+['route_c_loop.sv']:(d/n).write_bytes(files[n])
                (d/(top+'.sv')).write_text(tb,encoding='ascii')
                log=build(d,top,common+['route_c_loop.sv',top+'.sv'])
                raw=json.dumps({bridge:link,top:log},ensure_ascii=True).encode();(out/(name+'.json')).write_bytes(raw)
                record=checker.scorecard(raw)
                if seed==0x1555 and order=='original':assert raw==(BASE/'reply.json').read_bytes()
                rr=[checker.parse_record(line,i) for i,line in enumerate(z for z in log.splitlines() if z.startswith('record '))]
                row.update(record,ok=True,scores=[[v['left'],v['right']] for v in rr],choices=[v['action'] for v in rr],valid=[v['valid'] for v in rr],phase=rr[0]['phase'],updates=rr[0]['updates'])
            except Exception as exc:row['error']=repr(exc)
            return row
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(10,os.cpu_count() or 1)) as pool:
            futures=[pool.submit(one,t) for t in tasks]
            for fut in concurrent.futures.as_completed(futures):
                row=fut.result();results.append(row)
                with (out/'records.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
                if not row['ok'] or len(results)%8==0:print(len(results),row['id'],row.get('error','OK')[:240],flush=True)
    summary={}
    for order in ORDER:
        subset=[r for r in results if r['order']==order];ok=[r for r in subset if r['ok']];assert len(subset)==16
        summary[order]=dict(planned=16,valid=len(ok),engineering_failures=16-len(ok),paired=sum(r['paired_observation'] for r in ok),
           strict=sum(r['decision_audit']['both_by_latency'] for r in ok),
           both_score_orders=sum(r['scores'][0][0]>r['scores'][0][1] and r['scores'][1][0]<r['scores'][1][1] for r in ok),
           tie_affected=sum('tie_rng' in r['decision_audit']['source'][:2] for r in ok),explore_affected=sum('explore' in r['decision_audit']['source'][:2] for r in ok),
           matched_masked=sum(r['choices'][2:3]==r['choices'][3:] and r['scores'][2]==r['scores'][3] for r in ok))
    assert sha(Path(__file__).read_bytes())==meta['script'] and all(sha((SRC/n).read_bytes())==v for n,v in ref['source'].items())
    report=dict(elapsed=round(time.monotonic()-start,2),backend='RTL simulation only',hardware_frames=0,results=summary,records=sha((out/'records.jsonl').read_bytes()),design=sha((out/'design.json').read_bytes()))
    save('summary.json',report);print(json.dumps(report),flush=True)
    if not all(r['ok'] for r in results):sys.exit(1)
if __name__=='__main__':main()
