"""Entry point for a continuing offline memory research lab."""
from pathlib import Path
import json,os,sys,time,argparse,subprocess,shutil,tempfile,contextlib
from agent.common import ROOT,OUT,atomic,read,save,rows,sha,now,single_lock,set_local,low_priority
set_local(1)
def summary(folder):
    from agent.report import report,dashboard
    folder.mkdir(parents=True,exist_ok=True)
    if (OUT/'stale_results.json').exists():
        from agent.stale_report import document
        atomic(folder/'公开检索复验.md',document())
    if (OUT/'multivalue/results.json').exists():
        from agent.multireport import render
        atomic(folder/'多值记忆公开复验.md',render())
    from agent.watch import snapshot
    snapshot(folder)
    d=report(folder)
    from agent.notebook import render as notebook
    notebook(folder)
    if all((OUT/name).is_file() for name in ['bemula/experiments/controls.json','replication.json','frontier/complete.json','reference/check/results.json']):
        from agent.synthesis import make
        if folder.resolve().parent==ROOT or folder.name=='持续研究':make(folder)
    print(dashboard(d),flush=True)
def verify(full=False):
    from agent.independent import audit
    if not __debug__:raise RuntimeError('Assertions must be enabled')
    manifest=ROOT/'SHA256SUMS.txt'
    if manifest.is_file():
        # This list protects the immutable release. New runs are held in separate paths.
        for line in manifest.read_text(encoding='utf8').splitlines():
            h,f=line.split('  ',1)
            path=(ROOT/f).resolve(strict=True)
            assert path.is_relative_to(ROOT) and sha(path)==h,f
        print('File hashes OK',flush=True)
    data=audit()
    if full:
        from agent.recheck import full as thorough_check
        data['full']=thorough_check()
    return data
def start(args,resume=False):
    from agent.inbox import cycle
    if not (0<args.hours<=240) or args.rounds<1:raise ValueError('hours and rounds must be positive, hours <= 240 per invocation')
    if resume and (OUT/'STOP').is_file():(OUT/'STOP').unlink()
    if (OUT/'STOP').exists():raise RuntimeError('stop marker present; use resume explicitly')
    limit=time.time()+args.hours*3600;root=OUT
    phase=cycle(root,limit,default=True,max_new=args.rounds)
    if args.recheck_builtin and not (OUT/'STOP').exists():
        # A new directory never replaces the original research evidence.
        from agent.learn import run_builtin,run_study
        ref=next((p.parent for p in (OUT/'renewal').glob('*/study.json') if read(p)['builtin']),None)
        target=run_builtin(OUT/'retrain')
        phase=run_study(target,limit,args.rounds)
        if phase=='complete' and ref and (ref/'result.json').is_file():
            if read(target/'result.json')!=read(ref/'result.json'):raise RuntimeError('retraining output differs; inspect environment')
            print('CPU retraining reproduced the archived metrics.',flush=True)
    summary(args.report_dir)
    print('phase',phase,flush=True)
    if phase=='rejected_input':
        print('One or more inputs did not pass validation. See workspace/intake.json.',flush=True)
        sys.exit(2)
def launch_gpu(args):
    from agent.work_queue import local_chain
    paths=[s.resolve(strict=True) for s in [args.model,args.small,args.quant]]
    if (OUT/'STOP').exists():raise RuntimeError('stop marker present; resume explicitly first')
    if not 0<args.hours<=240:raise ValueError('unsupported run budget')
    until=time.time()+args.hours*3600
    os.environ['LAB_REPORT_DIR']=str(args.report_dir)
    end=local_chain(*[str(s) for s in paths],until,args.steps)
    summary(args.report_dir);print('phase',end)
    if end=='error':sys.exit(2)
def main():
    if not __debug__:raise RuntimeError('Use Python with assertions enabled')
    p=argparse.ArgumentParser(description='Local experiment controller for revisable agent memory')
    flags=p.add_subparsers(dest='cmd',required=True)
    def report_cmd(tag):
        sub=flags.add_parser(tag);sub.add_argument('--report-dir',type=Path,default=ROOT/'reports');return sub
    for k in ('run','resume'):
        a=report_cmd(k);a.add_argument('--hours',type=float,default=1.);a.add_argument('--rounds',type=int,default=28)
        a.add_argument('--recheck-builtin',action='store_true')
    report_cmd('status');report_cmd('report');report_cmd('open')
    w=report_cmd('watch')
    w.add_argument('--hours',type=float,default=8.)
    w.add_argument('--poll',type=float,default=30.)
    w.add_argument('--resume',action='store_true')
    w.add_argument('--continuous',action='store_true')
    e=report_cmd('explore');e.add_argument('--hours',type=float,default=1.)
    flags.add_parser('challenges')
    flags.add_parser('replicate')
    flags.add_parser('stop')
    v=flags.add_parser('verify');v.add_argument('--full',action='store_true')
    g=report_cmd('gpu');g.add_argument('--model',type=Path,required=True);g.add_argument('--small',type=Path,required=True)
    g.add_argument('--quant',type=Path,required=True);g.add_argument('--hours',type=float,default=8.)
    g.add_argument('--steps',nargs='+',choices=['readers','meme','scope','diagnostic'],default=['readers','meme','scope'])
    args=p.parse_args();os.chdir(ROOT)
    if args.cmd in ('status','report','open'):
        summary(args.report_dir)
        if args.cmd=='open':
            import webbrowser
            target=args.report_dir/'实验数据与取舍.html'
            if not target.is_file():target=args.report_dir/'运行总览.md'
            webbrowser.open(target.resolve().as_uri())
    elif args.cmd=='watch':
        from agent.watch import watch
        print('phase',watch(args.report_dir,args.hours,args.poll,args.resume,args.continuous))
    elif args.cmd=='challenges':
        from agent.challenges import install
        install(ROOT/'inbox')
    elif args.cmd=='replicate':
        from agent.replicate import replicate
        replicate()
    elif args.cmd=='explore':
        from agent.watch import explore
        if not 0<args.hours<=240:raise ValueError('invalid hours')
        print(explore(args.report_dir,time.time()+args.hours*3600));summary(args.report_dir)
    elif args.cmd=='stop':
        atomic(OUT/'STOP',now()+'\n');print('Stop requested. Running work will checkpoint at a safe boundary.')
    elif args.cmd=='verify':verify(args.full)
    elif args.cmd=='gpu':launch_gpu(args)
    else:start(args,resume=args.cmd=='resume')
if __name__=='__main__':main()

