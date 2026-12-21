"""BGRW2 COM13 guard. Only interactive restore on a fresh original load can mutate RAM."""
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, subprocess, time, types, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TWINS = HERE.parents[3] / 'Twins'
REV = TWINS / 'B-Growth/rev2'
REL = REV / 'release_de14991729'
BASE = HERE / 'guard.zip'
EVIDENCE = 'trace_1797751533416617800.json'
PIN = {'link.py':'ded591e7a917121dc84b1e52680b025ee0b903ebc271547f42e1459271c0050d',
       'trace.py':'e782326edc89750bc3787077f035ec2e7ebfc776f2a86d00b2b42579bef18307',
       EVIDENCE:'4796b965cb99b19318adaf009c1b0957271126d0d0aef0f664747fd729ec282e',
       'release_de14991729/manifest.json':'550f7a3aad7d9183a58316f0dc631bbe9250b512683fac5c6b020e95c4583c31'}
READ = {0,19,20,21,22,26,27,28,29,30,31}
SCAN = [(19,0),(22,0),(22,1),(26,0),(27,0),(28,0)] + [
    (op,i) for i in range(32) for op in (21,29,31)] + [
    (op,i) for i in range(1024) for op in (20,30)] + [(19,0)]

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def pending():
    for parent in (TWINS/'Agent-B', REV):
        names = {f.name.lower() for f in parent.iterdir()}
        need(not names.intersection({'pending.json','.busy'}), f'pending or busy: {parent}')

def verified():
    def load(name, digest):
        data = (REV/name).read_bytes()
        need(hashlib.sha256(data).hexdigest()==digest, 'hash mismatch: '+name)
        return data
    files = {n:load(n,h) for n,h in PIN.items()}
    manifest = json.loads(files['release_de14991729/manifest.json'])
    for n,h in manifest['sources'].items():
        files[n] = load(n,h)
    for n,k in [('twin_b.sbit','bit'),('growth.svf','svf')]:
        name = REL.name+'/'+n
        files[name] = load(name,manifest[k])
    return files

def module(name, files):
    m = types.ModuleType(name)
    m.__file__ = str(REV/(name+'.py'))
    sys.modules[name] = m
    exec(compile(files[name+'.py'],m.__file__,'exec'),m.__dict__)
    return m

def trace_ops():
    # Exact trace.main after CLEAR. Neither hardware path sends CLEAR.
    s = link.sample
    return [s(15,True,(1,1,1,1)),s(240,True),s(3840,True),s(61440,True)] + \
        [s(15,True),s(240),s(240,True),s(3840)]*4 + [(19,0)] + \
        [(29,i) for i in range(4)] + [(30,i) for i in (1,32,34)] + [(25,1)] + [(31,i) for i in range(4)]

def rounds(n):
    while n>0:
        k = min(n,255)
        yield (23,k)
        n -= k

def simulate(target):
    need(1<=target<=65535,'invalid sweep target')
    ops = trace_ops()
    extra = list(rounds(target-1))  # observation 16 already aged once
    commands = SCAN + ops + extra + SCAN
    tb = '''module guard_tb;
reg clk=0,rst=1,start=0; reg [7:0] op; reg [87:0] packet;
wire done,available; wire [127:0] result;
growth dut(clk,rst,start,op,packet,done,result,available);
always #1 clk=~clk;
task issue(input [7:0] code,input [87:0] arg);
begin
 while(!available) @(negedge clk);
 op=code; packet=arg; start=1; @(negedge clk); start=0;
 while(!done) @(negedge clk);
 $display("%032h",result);
end endtask
initial begin repeat(3) @(negedge clk); rst=0;
'''+''.join(f'issue({op},88\'h{a:x});\n' for op,a in commands)+'end endmodule\n'
    # End the clock after the last response.
    tb = tb.replace('end endmodule','$finish; end endmodule')
    worker = (HERE/'guard_ivl.py').read_text(encoding='utf8')
    res = subprocess.run(['wsl.exe','--exec','python3','-BS','-c',worker],cwd=REV,
                         input=tb.encode(),stdout=subprocess.PIPE,check=True,timeout=1800)
    data = [int(x,16).to_bytes(16,'little') for x in res.stdout.splitlines() if len(x)==32]
    need(len(data)==len(commands),'incomplete simulation')
    r = data[len(SCAN):len(SCAN)+len(ops)]
    old = json.loads(files[EVIDENCE])
    for key,actual in [('status',link.status(r[20])),('cells',list(map(trace.birth,r[21:25]))),
                       ('synapses',list(map(trace.edge,r[25:28]))),('propagation',list(map(trace.propagation,r[29:])) )]:
        need(old[key]==actual,'historical trace mismatch: '+key)
    need(all(x==b'\x17'+bytes(15) for x in data[len(SCAN)+len(ops):-len(SCAN)]),'aging failed')
    return data[:len(SCAN)],r,data[-len(SCAN):]

def scan(call):
    result = []
    for op,a in SCAN:
        need(op in READ,'read fence')
        d = call(op,a)
        need(len(d)==16,'bad payload')
        result.append(d)
    return result

def compare(actual,expected,minimum,seconds,blank=False):
    need(len(actual)==len(expected)==len(SCAN),'short scan')
    counts = []
    for (op,i),a,b in zip(SCAN,actual,expected):
        if op in (19,20):
            pos = 7 if op==19 else 4
            counts.append(int.from_bytes(a[pos:pos+2],'little'))
            a,b = (x[:pos]+x[pos+2:] for x in (a,b))
        need(a==b,f'op {op} address {i}: {a.hex()} != {b.hex()}')
    need(minimum<=counts[0] and counts==sorted(counts) and counts[-1]-counts[0]<=1+int(seconds/29), 'sweep rollback/wrap or jump')
    if blank:
        need(counts[-1]==0,'not fresh: first natural sweep already occurred')
    else:
        need(actual[5]==bytes(16) and all(d[2:4]==bytes(2) for (op,_),d in zip(SCAN,actual) if op==20),'not quiescent')
        need(actual[0][:7]==bytes.fromhex('13040114000400'),'not original experiment')
    return counts[-1]

def decode(log):
    need(len(log)==len(SCAN)+1,'unexpected frame count')
    result = []
    for j,(pair,(op,a)) in enumerate(zip(log,[(0,None)]+SCAN)):
        tx,rx = map(bytes.fromhex,pair)
        if j==0:
            seq = tx[3]
            a = int.from_bytes(tx[4:15],'little')
        need(tx==link.packet(op,(seq+j)&255,a),'unexpected tx')
        d = link.decode(tx,rx)
        if j:
            result.append(d)
        else:
            need(d==bytes.fromhex('0114000447')+tx[4:15],'bad identity')
    return result

def observe():
    pending()
    start = time.time_ns()
    with link.hardware() as (call,log):
        scan(call)
    pending()
    return dict(start_ns=start,end_ns=time.time_ns(),pending=False,frames=log,sequence=trace_ops())

def validate(record):
    need(record['pending'] is False and list(map(tuple,record['sequence']))==trace_ops(),'invalid archive')
    state = decode(record['frames'])
    target = link.status(state[-1])['sweeps']
    blank,replies,rtl = simulate(target)
    compare(state,rtl,1,(record['end_ns']-record['start_ns'])/1e9)
    need(link.status(rtl[-1])['sweeps']==target,'RTL sweep mismatch')
    return state,target,blank,replies

def restore(state,target,blank,replies,*,fresh_receipt=None):
    if fresh_receipt is None:
        phrase = 'RELOADED de14991729 COM13'
        need(sys.stdin.isatty() and input('Fresh original bitstream only. Type '+phrase+': ')==phrase,'not confirmed')
    else:
        from datetime import datetime
        receipt=json.loads(fresh_receipt.read_bytes())
        need(fresh_receipt.parent==TWINS/'verification' and receipt['done'] and receipt['bytes']==9188552 and receipt['id']==['0x603899']*3 and receipt['sbit']==link.sha(REL/'twin_b.sbit') and receipt['svf']==link.sha(REL/'growth.svf'),'not a verified original load')
        need(0 <= time.time()-datetime.fromisoformat(receipt['finish']).timestamp() < 12,'stale receipt')
        need(link.sha(BASE)=='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e','baseline changed')
    pending()
    with link.hardware() as (call,log):
        compare(scan(call),blank,0,0,blank=True)
        pending()
        need(call(19)==blank[0],'not fresh')
        for (op,arg),expected in zip(trace_ops(),replies,strict=True):
            need(op in (16,18,19,29,30,31) or (op,arg)==(25,1),'write fence')
            need(call(op,arg)==expected,'trace mismatch; stop, do not retry in place')
        current = link.status(call(19))['sweeps']
        need(current==1,'unexpected sweep during replay')
        while current<target:
            n = min(255,target-current)
            need(call(23,n)==b'\x17'+bytes(15),'aging failed')
            after = link.status(call(19))['sweeps']
            need(current+n<=after<=current+n+1,'unexpected aging count')
            current = after
        t = time.monotonic()
        live = scan(call)
        compare(live,state,target,time.monotonic()-t)
        print('restore verified',link.status(live[-1]))
        return log

def main():
    global files,link,trace
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['capture','check','restore'])
    action = parser.parse_args().action
    pending()
    files = verified()
    link = module('link',files)
    trace = module('trace',files)
    if action=='capture':
        need(not BASE.exists(),'baseline exists; refusing overwrite')
        record = observe()
        state,target,_,_ = validate(record)
        with zipfile.ZipFile(BASE,'x',zipfile.ZIP_DEFLATED) as z:
            for name,data in files.items():
                z.writestr(name,data)
            z.writestr('guard.json',json.dumps(record,indent=2))
    else:
        with zipfile.ZipFile(BASE) as z:
            for name,data in files.items():
                need(z.read(name)==data,'archive mismatch: '+name)
            record = json.loads(z.read('guard.json'))
        state,target,blank,replies = validate(record)
        if action=='restore':
            return restore(state,target,blank,replies)
        fresh = observe()
        live = decode(fresh['frames'])
        compare(live,state,target,(fresh['end_ns']-fresh['start_ns'])/1e9)
        print('live',link.status(live[0]),'->',link.status(live[-1]))
    print(action,'PASS; pending absent; original files verified; RTL matches',len(SCAN),'reads;',len(record['frames']),'frames')
    print('baseline',link.status(state[0]),'->',link.status(state[-1]),'archive SHA256',link.sha(BASE))

if __name__=='__main__':
    main()
