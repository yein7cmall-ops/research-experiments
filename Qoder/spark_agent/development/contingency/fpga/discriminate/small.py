import sys,time,subprocess,json,struct,hashlib
from pathlib import Path
D=Path(__file__).resolve().parent
kind=sys.argv[1];assert kind in ['use','second','cells']
if kind=='cells':
 import cells as mod
 packets=list(mod.pages([92001,92002]))
else:
 import use as mod
 packets=list(mod.pages([91001,91002],kind=='second'))
t=time.perf_counter()
with (D/(kind+'.in')).open('w') as f:
 for key,p in packets:
  assert len(p)==561
  for x, in struct.iter_unpack('<I',p[33:545]):print(p[1:33][::-1].hex(),f'{x:08x}',file=f)
run=subprocess.run(['wsl.exe','--exec','bash','probe.sh',kind],cwd=D,stdout=subprocess.PIPE,timeout=120)
run.check_returncode();lines=run.stdout.decode().splitlines();raw=b''.join(bytes.fromhex(line[2:])[::-1] for line in lines if line.startswith('D '))
assert len(raw)==768*len(packets) and f'PASS {128*len(packets)}' in lines
z=mod.score(packets,raw);z['seconds']=round(time.perf_counter()-t,3);z['rawSha']=hashlib.sha256(raw).hexdigest();z['scope']='development RTL only';z['designSha']=hashlib.sha256((D/'design.json').read_bytes()).hexdigest()
print({k:v for k,v in z.items() if k!='records'})
for extension,data in [('bin',raw),('json',json.dumps(z,ensure_ascii=False,indent=1).encode())]:
 with (D/(kind+'_pilot.'+extension)).open('xb') as out:out.write(data)
