"""Prepare and verify the short L01 stream, no device I/O."""
import shutil,sys,subprocess,time
import habitat as H
from habitat import ROOT,need,sha,S,T,E,read
from prepare import qtools
D=ROOT/'short'
files=['learn.v','prob.v','twin_b.v','hh_latency.v','build.tcl','twin_b.fdc','test.sv','sim.sh','uart_tb.sv','plan.json','habitat.py','run_board.py','build_living.py','commands.in']
def check():
 for f in files:need(sha(ROOT/f)==sha(D/f),'drift '+f)
 return {f:sha(D/f) for f in files}|{'parent/'+f:sha(ROOT.parent/f) for f in ['sender/study.py','schedule.py','select_test.py','third.py','evaluate.py']}
def full_sim():return S.rtl(D)
def verify_sources():
 need(read(D/'rtl_metrics.json')['commands']==sha(D/'commands.in'),'command drift');need(sha(ROOT/'prob.v')==sha(ROOT.parent/'sender/prob.v'),'eligibility drift')
def main(mode):
 if mode=='rtl':
  D.mkdir();t=time.monotonic()
  for f in files:shutil.copyfile(ROOT/f,D/f)
  with (D/'sim.log').open('xb') as out:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=D,check=True,stdout=out,stderr=out,timeout=180)
  elapsed=time.monotonic()-t;log=(D/'sim.log').read_text();need('PASS: 1M' in log and f'L01 PASS pages={H.PAGES}' in log,'simulation')
  check();raw=full_sim();events,snaps=H.replay(raw);meta=H.archive(D/'rtl','RTL',events,snaps);H.disk_test(D/'rtl')
  need(all(sha(D/'rtl'/f)==sha(ROOT/'offline'/f) for f in ['main.jsonl','restore.jsonl','stable.jsonl','frozen.jsonl','main-640.json']),'offline divergence')
  rec=dict(seconds=elapsed,sha=E.short(raw),pages=H.PAGES,gate=meta['system'],commands=sha(D/'commands.in'),source=check());T.write(D/'rtl_metrics.json',rec);print(elapsed,rec['sha'],rec['gate']);return
 need(mode=='build','mode');q=qtools();import build
 verify_sources();z=read(D/'rtl_metrics.json');need(z['gate'] and check()==z['source'] and z['sha']==E.short(full_sim()),'gate')
 q.R=D;q.D=D;q.report=dict(seconds={},type='L01 short only',sources=check(),audit=sha(ROOT/'habitat.py'),gate=True,metrics=sha(D/'rtl_metrics.json'),simSHA=z['sha'],rtl={f:sha(D/f) for f in build.files})
 q.compile_image(True);need(q.report['sources']==check(),'changed build');q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
if __name__=='__main__':main(sys.argv[1])
