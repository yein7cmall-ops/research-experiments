"""Generate an instrumented copy; run PDS timing only, no bitstream or board operations."""
import subprocess,sys,pathlib,hashlib,tempfile,time,re,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SRC=ROOT/'src'
BASE=ROOT/'results/run-1797850613310494140/summary.json'
FO=ROOT.parent.parent/'10e98a5a0029d0ec19acecdc/Twins/B-001-shared/living/fast/compiled/release_8b52844b70/manifest.json'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def once(text,a,b):
    if text.count(a)!=1:raise ValueError('Unexpected input RTL: '+a)
    return text.replace(a,b)

def stage(d):
    meta=json.loads(BASE.read_bytes());old=json.loads(FO.read_bytes());assert meta['state']=='OFFLINE_CHECKED_ONLY'
    for n,h in meta['source'].items():assert sha(SRC/n)==h
    for n in ('counter.v','hh_latency.v','prob.v','growth.v'):shutil.copyfile(SRC/n,d/n)
    for n in ('twin_b.v','twin_b.fdc'):
        assert sha(HERE/n)==old['sources'][n];shutil.copyfile(HERE/n,d/n)
    for n in ('adapter.v','build.tcl'):shutil.copyfile(HERE/n,d/n)
    neuron=(SRC/'learn.v').read_bytes().split(b'endmodule',1)[0]+b'endmodule\n`default_nettype wire\n'
    (d/'neuron.v').write_bytes(neuron)
    shutil.copyfile(SRC/'route_c_bridge.sv',d/'route_c_bridge.v')
    # Add a read-only port to existing F01 snapshot words. Do not edit training or choice logic.
    loop=(SRC/'route_c_loop.sv').read_text(encoding='ascii')
    loop=once(loop,'output wire [15:0] rng_view','output wire [15:0] rng_view, input wire [15:0] init_seed, input wire audit_read, input wire [6:0] audit_index, output wire audit_ack, output wire [47:0] audit_data')
    # Sample the chosen seed only at D0, before either matrix is learned.
    loop=once(loop,"(state==BOOT)?{240'd0,SEED}","(state==BOOT)?{240'd0,(init_seed==0 ? SEED : init_seed)}")
    loop=once(loop,' neuron nn(',''' wire reading=audit_read && ready && !req && !fb_valid && audit_index>=5 && audit_index<=90;
 assign audit_ack=nn_done;
 assign audit_data=nn_result;
 neuron nn(''')
    loop=once(loop,'.start(nn_start||local_fire)','.start(nn_start||local_fire||reading)')
    loop=once(loop,".index(7'd0),.write_w(1'b0)",".index(reading ? audit_index : 7'd0),.write_w(1'b0)")
    (d/'route_c_loop.v').write_bytes(loop.encode('ascii'))
    return {p.name:sha(p) for p in d.iterdir() if p.is_file()}

def build():
    if not __debug__:raise RuntimeError('require checks')
    out=ROOT/'results'/('pnr-'+str(time.time_ns()));out.mkdir();start=time.monotonic();meta={'hardware_frames':0,'type':'PG2L200H-6FBB484 offline timing only'}
    print('evidence',out,flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix='routeC_',dir='C:/temp/spark_200h_2319',ignore_cleanup_errors=True) as temp:
            d=Path(temp);meta['inputs']=stage(d);shutil.copytree(d,out/'source')
            with (out/'pds.log').open('xb') as log:
                p=subprocess.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','routeC'],cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=540)
            lines=(out/'pds.log').read_bytes().decode('gb18030','replace').splitlines()
            meta['errors']=[s for s in lines if s.startswith('E:')];meta['warnings']=[s for s in lines if s.startswith('W:')];meta['rc']=p.returncode
            if p.returncode!=0 or meta['errors'] or not any('ROUTE_C_OFFLINE_DONE' in s for s in lines):
                raise RuntimeError((meta['errors'] or lines[-10:])[:10])
            for n in ['report_timing/twin_b.rtr','place_route/twin_b.prr']:shutil.copyfile(d/n,out/Path(n).name)
            timing=(out/'twin_b.rtr').read_text(errors='replace');io=(out/'twin_b.prr').read_text(errors='replace')
            pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',io,re.M)
            assert sorted(pins)==sorted(map(tuple,oldpins()))
            meta['pins']=pins;meta['clock']=next(line.strip() for line in timing.splitlines() if '50.0000 MHz' in line)
            meta['timing_met']='All Constraints Met' in timing
            meta['modules']=[s[:105] for s in io.splitlines() if s.startswith('| twin_b') or ('+ ' in s and s.startswith('|'))][:18]
            assert all(sha(d/n)==v for n,v in meta['inputs'].items())
            print(meta['clock'],meta['timing_met'],meta['modules'],flush=True)
            assert meta['timing_met'],'Timing failed'
            meta['state']='PNR_ONLY'
    except BaseException as e:meta['state']='FAILED';meta['reason']=str(e);raise
    finally:
        meta['seconds']=round(time.monotonic()-start,2)
        (out/'summary.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf8')

def oldpins():return [('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]
if __name__=='__main__':build()
