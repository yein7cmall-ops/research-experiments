"""Drive the serial adapter at its command boundary; compare to sealed bare-core logs."""
import json,subprocess,sys,time,tempfile,hashlib,concurrent.futures,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build import stage,sha,HERE,ROOT,BASE
PANEL=ROOT/'results/phase-1797851104607699968'

def harness():
    body=(HERE/'adapter_tb.sv').read_text().split('initial begin',1)[0]
    return body+'''integer arm,rc,seed,rev;reg [47:0] status;
initial begin
 if(!$value$plusargs("seed=%h",seed))$fatal(1,"missing seed");
 repeat(4)@(negedge clk);rst=0;repeat(1100)@(negedge clk);
 for(arm=0;arm<4;arm=arm+1)begin
  command(8'hc0,seed);snapshot();if(observed!==0 || old_phase!==seed[15:0])$fatal(1,"bad seed/reset");
  for(i=0;i<6;i=i+1)begin
   command(8'hc1,{7'd0,1'b0,5'd24,1'b0,16'h3333,2'd1});
   if(header[1]!==1 || header[4]!==1)$fatal(1,"no committed move");
   command(8'hc2,header[5]?16'h00f0:16'h000f);
  end
  for(i=0;i<3;i=i+1)begin edge_in(16'h333c,16'h0f00);edge_in(16'hccc3,16'hf000);end
  for(i=0;i<12;i=i+1)begin
   stimulus=i%2==0?16'h333c:16'hccc3;
   command(8'hc1,{7'd0,1'b0,5'd24,(i%4<2),stimulus,2'd2});
   if(header[1] && header[4])command(8'hc2,(i%2==0)?32'h10000:0);
   else if(!header[6])$fatal(1,"missing direct action");
  end
  for(i=0;i<3;i=i+1)begin
   edge_in(16'h000f,(arm%2==0)?16'h0f00:16'hf000);
   edge_in(16'h00f0,(arm%2==0)?16'hf000:16'h0f00);
  end
  snapshot();weights=observed;
  $display("matrix %0d %01024h",arm,weights);
  for(rev=0;rev<2;rev=rev+1)begin
   command(8'hc1,{7'd0,(arm>=2),5'd24,(rev==0),16'h3333,2'd3});status=header;
   if(!status[3] || status[8] || status[9] || status[1])$fatal(1,"invalid test status");
   $display("choice %0d %0d %b %b %b",arm,rev,status[5],status[4],status[7]);
   for(j=1;j<=7;j=j+1)begin issue(8'hc1,0,j);$display("word %0d %012h",j,word);end
   snapshot();if(observed!==weights)$fatal(1,"learning during test");
  end
 end
 $display("PASS adapter panel");$finish;
end
initial begin #120000000;$fatal(1,"timeout");end
endmodule
`default_nettype wire
'''

def compare(seed,log,ref):
    raw=ref.splitlines();items=iter(log.splitlines());count=0
    for k in range(4):
        assert next(items)==next(s for s in raw if s.startswith(f'matrix {k} '))
        row=next(s for s in raw if s.startswith(f'record {k} ')).split();rev=next(s for s in raw if s.startswith(f'reverse {k} ')).split()
        for y,action in enumerate((row[5:8],rev[2:5])):
            assert next(items).split()==['choice',str(k),str(y),*action]
            got=[]
            for j in range(1,8):
                key,i,v=next(items).split();assert key=='word' and int(i)==j;got.append(int(v,16))
            assert got[0]==(1<<32)+int(row[8]);assert got[1:3]==[int(x)%2**32 for x in row[3:5]]
            assert [got[3]+(got[4]<<48),got[5]+(got[6]<<48)]==[int(x,16) for x in row[10:12]]
            count+=1
    assert next(items)=='PASS adapter panel';return count

def main():
    if not __debug__:raise RuntimeError('checks required')
    design=json.loads((PANEL/'design.json').read_bytes());rows=[json.loads(z) for z in (PANEL/'records.jsonl').read_bytes().splitlines()]
    assert sha(PANEL/'design.json')=='670e0d3940dc9386fe71e0c0f491ebc44f2fa645b1afc3c08374201e9ef48060'
    assert sha(PANEL/'records.jsonl')=='0efd667c7d11fd762f8ad16d1813a96778ec89a1e4a529c95272e27f452aa18c'
    tests=[r for r in rows if r['layout']=='original'];assert len(tests)==16 and {r['seed'] for r in tests}=={r['seed'] for r in design['trials']}
    out=ROOT/'results'/('protocol-'+str(time.time_ns()));out.mkdir();print(out,flush=True);start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='route-c-check-',dir='/tmp') as temp:
        d=Path(temp);inputs=stage(d);tool=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes()
        assert hashlib.sha256(tool).hexdigest()==json.loads(BASE.read_bytes())['package']
        (d/'tool.deb').write_bytes(tool);subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=d,check=True)
        lib=d/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=d/'tool/usr/bin'
        (d/'test.sv').write_text(harness(),encoding='ascii');shutil.copyfile(d/'test.sv',out/'test.sv')
        cmd=[bin/'iverilog','-g2012','-B',lib,'-s','adapter_tb','-o','panel.vvp',*sorted(p.name for p in d.glob('*.v')),'test.sv']
        c=subprocess.run(cmd,cwd=d,capture_output=True,timeout=15);assert not c.returncode and not c.stderr,c.stderr
        def one(row):
            p=subprocess.run([bin/'vvp','-M',lib,'panel.vvp',f"+seed={row['seed']:04x}"],cwd=d,capture_output=True,timeout=145)
            name=row['id']+'.log';(out/name).write_bytes(p.stdout+p.stderr)
            try:
                assert not p.returncode and not p.stderr,(p.stdout+p.stderr)[-300:]
                assert sha(PANEL/name)==row['trace']
                count=compare(row['seed'],p.stdout.decode('ascii'),(PANEL/name).read_text())
                return dict(name=name,matched=count,sha=sha(out/name),reference=row['trace'])
            except Exception as exc:return dict(name=name,error=repr(exc),matched=0)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(one,tests))
    meta=dict(physical_frames=0,kind='RTL page replay, not pin timing',driver=sha(Path(__file__)),harness=sha(out/'test.sv'),inputs=inputs,records=results,matched=sum(r['matched'] for r in results),seconds=round(time.monotonic()-start,2))
    (out/'summary.json').write_text(json.dumps(meta,indent=2));print(meta['matched'],'of 128',meta['seconds'],[r for r in results if 'error' in r][:3]);assert meta['matched']==128
if __name__=='__main__':main()
