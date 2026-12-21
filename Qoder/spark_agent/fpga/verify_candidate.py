"""Check one offline PDS result. Never connect to a board or infer board identity from the compile."""
import hashlib
import json
from pathlib import Path
import re
import sys
import prepare_pds

ROOT = Path(__file__).resolve().parent

def check(condition, message):
    if not condition:
        raise ValueError(message)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def audit(d):
    rec = json.loads((d/'result.json').read_bytes())
    check(rec['candidate'] and rec['exit']==0 and rec['errors']==[] and rec['programmed'] is False, 'unverified compilation')
    data, meta = prepare_pds.content()
    src = ROOT / ('pds_src_'+meta['rtl_sha256'][:12])
    check((d/'spark_top.v').read_bytes()==data,'wrong RTL')
    for name in ('spark_top.v','spark_top.fdc','build.tcl'):
        check(digest(d/name)==rec['inputs'][name]==digest(src/name),'input drift '+name)
    check(len(rec['bitstreams'])==1,'ambiguous bitstream')
    bit = d/'generate_bitstream/spark_top.sbit'
    item = rec['bitstreams'][0]
    check(item['name'].replace('\\','/')=='generate_bitstream/spark_top.sbit' and bit.stat().st_size==item['size']>0 and digest(bit)==item['sha256'],'bitstream mismatch')
    def text(f):return (d/f).read_bytes().decode('gb18030','replace')
    check('Generating Programming File done.' in text('generate_bitstream/spark_top.bgr'),'flow incomplete')
    check('Found 0 error(s), 0 critical warning(s), 0 warning(s), out of 15 constraint(s)' in text('constraint_check/constraint_check.ccr'),'constraint check')
    prr=text('place_route/spark_top.prr');prt=text('place_route/spark_top_prr.prt')
    expected=[('clk','input','R4','BANKR5','1.5','LVCMOS15'),('reset_n','input','U7','BANKR5','1.5','LVCMOS15'),('uart_tx','output','D17','BANKL3','3.3','LVCMOS33')]
    used=[]
    for line in prr.splitlines():
        values=tuple(v.strip() for v in line.split('|')[1:7])
        if len(values)==6 and values[1] in ('input','output','inout'):used.append(values)
    check(sorted(used)==sorted(expected),'unexpected routed ports')
    for port,direction,pin,bank,*_ in expected:
        check(any(x.startswith(pin+'|') and x.endswith('|'+port+'|'+direction+'|YES') and '|'+bank+'|' in x for x in prt.splitlines()),port)
    timing=text('report_timing/spark_top.rtr')
    for key,val in [('Design','spark_top'),('Device','PG2L200H'),('Speed Grade','-6'),('Package','FBB484')]:
        check(re.search(r'\| '+key+r'\s*:\s*'+val+r'\s*$',timing,re.M),key)
    check('Design Summary : All Constraints Met.' in timing,'timing failed')
    check(re.search(r'sys_clk\s+50\.0000 MHz', timing),'wrong frequency')
    slacks={}
    for name in ('Setup','Hold'):
        for corner in ('Slow','Fast'):
            sub=timing.split(name+' Summary('+corner+' Corner):',1)[1].split('=====',1)[0]
            row=next(l.split() for l in sub.splitlines() if l.strip().startswith('sys_clk '))
            check(row[1]=='sys_clk' and float(row[2])>0 and float(row[3])==0 and int(row[4])==0 and int(row[5])>0,'internal timing')
            slacks[name+' '+corner]=float(row[2])
    return dict(candidateOnly=True, physicalTest=False, bitstream=item, part='PG2L200H-6FBB484',pins=used,frequencyMHz=50,
        internalMarginsNs=slacks,preSilicon='Pre-silicon' in timing,unconstrainedExternalTiming=['reset_n','uart_tx'],
        limitations='Check the physical board marking and schematic before any separately approved volatile SRAM operation. No flash, no eFuse. This checks file consistency, not hardware behavior. No measured I/O delays.')

if __name__=='__main__':
    directory=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'candidate_200h_484'
    print(json.dumps(audit(directory),indent=2))
