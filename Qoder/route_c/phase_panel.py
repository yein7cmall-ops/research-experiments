"""Pre-specified phase coverage check on actual Icarus RTL. No device access.
Not a population estimate: six independent-edge contacts must be balanced first.
"""
from pathlib import Path
import sys, json, collections, concurrent.futures, time, hashlib, subprocess,tempfile,os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replicate import checker,sha,SRC,ROOT,BASE,SEEDS

def next_phase(r):return ((r<<1)&65535)|((r>>15^r>>13^r>>12^r>>10)&1)

def sample():
    pools=collections.defaultdict(list)
    for init in range(1,65536):
        phase=init;vis=[0,0]
        for t in range(18):
            if t<6 and not ((phase>>7)&7==0 and (phase>>4)&3==3):vis[(phase>>6)&1]+=1
            phase=next_phase(phase)
        if vis==[3,3]:pools[(phase>>7)&7].append((init,phase))
    assert sum(map(len,pools.values()))==17280
    draws=[]
    for key in range(8):
        candidates=[p for p in pools[key] if p[0] not in SEEDS]
        draws+=sorted(candidates,key=lambda p:sha(f'route-C-fixed-draw-01:{p[0]}'.encode()))[:2]
    return draws,{k:len(v) for k,v in pools.items()}

def replace(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)

def source(tb,seed,layout):
    assert tb.count("16'h1555")==2
    tb=tb.replace("16'h1555",f"16'h{seed:04x}")
    if layout=='permuted':
        codes=[0x9999,0x00f0,0x6666,0x000f,0x333c,0x0f00,0xccc3,0xf000]
        dummy=[x for x in range(1,512) if x.bit_count()==4 and x not in codes][:16]
        seq=sorted(codes+dummy,key=lambda x:sha(f'order-01:{seed}:{x}'.encode()))
        assert len(set(seq))==24 and min((a^b).bit_count() for a in seq for b in seq if a!=b)>1
        anchor='   for(j=0;j<6;j=j+1)experience(EXPLORE,A,0);'
        tb=replace(tb,anchor,''.join(f"   show_edge(16'h{x:04x},16'h{x:04x});\n" for x in seq)+anchor)
        tb=tb.replace('dut.bg.live!==8','dut.bg.live!==24').replace('dut.bg.observations!==36','dut.bg.observations!==84')
    # The second goal receives no feedback, and may not alter the readout or G edges.
    anchor='   test_once(idx);'
    tb=replace(tb,anchor,anchor+'''
   issue(TEST,A,0,idx>=2);awaiting_action=0;
   while(!done && !fault)begin
    if(action_valid)begin
     if(awaiting_action)$fatal(1,"duplicate reversed decision");awaiting_action=1;chosen=action;
    end
    @(negedge clk);
   end
   if(fault || !sealed || missing || weight_write || dut.nn.pending || phase!==shared_rng ||
      elapsed[idx]!=clock_no-issued || (awaiting_action && chosen!==action) || awaiting_action===resting ||
      tr0!==traces0[idx] || tr1!==traces1[idx] || s0!==pleft[idx] || s1!==pright[idx])$fatal(1,"reverse: state drift");
   for(j=0;j<256;j=j+1)if(dut.nn.w[j]!==shared_w[j])$fatal(1,"reverse: readout changed");
   for(j=0;j<1024;j=j+1)if(dut.bg.mem[j]!==frozen_g[j])$fatal(1,"reverse: G changed");
   $display("reverse %0d %b %b %b %0d",idx,action,awaiting_action,exploring,phase);''')
    checker.screen(tb.encode('ascii'));return tb

def audit(text,bridge,phase):
    lines=text.splitlines();extra=[s.split() for s in lines if s.startswith('reverse ')]
    plain='\n'.join(s for s in lines if not s.startswith('reverse '))+'\n'
    logs=dict(zip(checker.TOPS,(bridge,plain)));info={};raw=checker.check_logs(logs,diagnostics=info)
    assert len(extra)==4
    rows=[checker.parse_record(s,i) for i,s in enumerate(a for a in lines if a.startswith('record '))]
    rev=[]
    for i,(_,idx,choice,valid,exp,r) in enumerate(extra):
        obs=rows[i];assert int(idx)==i and int(r)==phase==obs['phase'] and int(exp)==obs['explore']
        l0,l1=[checker.latency(-obs[k]) for k in ('left','right')]
        rest=((phase>>4)&3)==3 if int(exp) else checker.LAT[12]<min(l0,l1)
        motor=(phase>>6)&1 if int(exp) or l0==l1 else int(l1<l0)
        assert (int(choice),int(valid))==(motor,int(not rest))
        rev.append([motor,int(valid),not rest and not int(exp) and l0!=l1])
    assert rev[2]==rev[3]
    return dict(raw=raw,strict=info['both_by_latency'],reverse=all(rev[i][2] and rev[i][0]==1-i for i in [0,1]),
      directions=[r['action'] for r in rows],reverse_directions=[i[0] for i in rev],valid=[r['valid'] for r in rows],
      scores=[[r['left'],r['right']] for r in rows],phase=phase,updates=rows[0]['updates'],sources=info['source'],
      masked_equal=rows[2]['action']==rows[3]['action'] and rev[2]==rev[3])

def main():
    if not __debug__:raise RuntimeError('checks required')
    ref=json.loads((BASE/'summary.json').read_bytes());files={n:(SRC/n).read_bytes() for n in ref['source']}
    assert all(sha(v)==ref['source'][n] for n,v in files.items()) and ref['checker']==sha(Path(checker.__file__).read_bytes())
    pkg=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes();assert sha(pkg)==checker.PACKAGE
    out=ROOT/'results'/('phase-'+str(time.time_ns()));out.mkdir();start=time.monotonic()
    def save(n,obj):(out/n).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    draws,pools=sample();top=checker.TOPS[1];layouts=['original','permuted']
    trials=[dict(id=f'{k}-{s:04x}',seed=s,phase=r,layout=k) for k in layouts for s,r in draws]
    sources={t['id']:source(files[top+'.sv'].decode('ascii'),t['seed'],t['layout']) for t in trials}
    for t in trials:t['bench']=sha(sources[t['id']].encode())
    cfg=dict(backend='Icarus RTL only',hardware_frames=0,design='Fixed first 6 choices: both fork successors visited exactly three times. 2 seeds per LFSR bits 9:7 after 18 motor updates. First panel excluded. Original goal first, then opposite goal on same readout with no updates. Independent shuffled recruitment order is a stress test.',
      strict='Both original-direction choices correct, valid, nonexploratory and no tie. Also report both goals and masked control separately. Preserve failures. Not i.i.d. task draws.',population=pools,trials=trials,sources=ref['source'],checker=ref['checker'],code=sha(Path(__file__).read_bytes()))
    save('design.json',cfg);print(out,sha((out/'design.json').read_bytes()),flush=True)
    with tempfile.TemporaryDirectory(prefix='route-c-second-',dir='/tmp') as tmp:
        base=Path(tmp);(base/'tool.deb').write_bytes(pkg);subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=base,check=True,timeout=10)
        lib=base/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=base/'tool/usr/bin'
        def simulate(d,top,names):
            for cmd in ([bin/'iverilog','-g2012','-B',lib,'-s',top,'-o','test.vvp',*names],[bin/'vvp','-M',lib,'test.vvp']):
                p=subprocess.run(cmd,cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=115)
                if p.returncode or p.stderr:raise RuntimeError((p.stderr+p.stdout).decode(errors='replace')[-1500:])
            return p.stdout.decode('ascii')
        for n,v in files.items():(base/n).write_bytes(v)
        common=[*checker.OLD,'route_c_bridge.sv'];link=checker.TOPS[0];bridge=simulate(base,link,common+[link+'.sv']);(out/'bridge.log').write_text(bridge)
        def one(t):
            d=base/t['id'];d.mkdir();row=dict(**t,ok=False)
            try:
                if (ROOT/'STOP').exists():raise InterruptedError('STOP')
                for n in common+['route_c_loop.sv']:(d/n).write_bytes(files[n])
                tb=sources[t['id']].encode('ascii');(d/(top+'.sv')).write_bytes(tb);assert sha(tb)==t['bench']
                log=simulate(d,top,common+['route_c_loop.sv',top+'.sv']);(out/(t['id']+'.log')).write_bytes(log.encode())
                row.update(audit(log,bridge,t['phase']));row.update(ok=True,trace=sha(log.encode()))
            except Exception as e:row.update(error=repr(e))
            return row
        results=[]
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1,10)) as pool:
            for fut in concurrent.futures.as_completed([pool.submit(one,t) for t in trials]):
                r=fut.result();results.append(r)
                with (out/'records.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(r)+'\n')
                if not r['ok'] or len(results)%8==0:print(len(results),r['id'],r.get('error','OK')[:280],flush=True)
    summary={}
    for k in layouts:
        valid=[r for r in results if r['layout']==k and r['ok']]
        summary[k]=dict(planned=16,valid=len(valid),strict=sum(r['strict'] for r in valid),raw=sum(r['raw'] for r in valid),reverse=sum(r['reverse'] for r in valid),both=sum(r['strict'] and r['reverse'] for r in valid),masked_equal=sum(r['masked_equal'] for r in valid),
              sources=dict(collections.Counter('/'.join(r['sources'][:2]) for r in valid)))
    assert sha(Path(__file__).read_bytes())==cfg['code'] and all(sha((SRC/n).read_bytes())==v for n,v in ref['source'].items())
    report=dict(elapsed=round(time.monotonic()-start,2),backend=cfg['backend'],hardware_frames=0,results=summary,design=sha((out/'design.json').read_bytes()),records=sha((out/'records.jsonl').read_bytes()))
    save('summary.json',report);print(json.dumps(report),flush=True)
    if len(results)!=32 or not all(r['ok'] for r in results):sys.exit(1)
if __name__=='__main__':main()
