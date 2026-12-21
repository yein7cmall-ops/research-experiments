"""User-supplied benchmark batches only, no tools, commands, plugins or automatic publication."""
from .common import *
from .learn import schema,create_batch,run_study,run_builtin
from .registry import Journal,monitor
import collections,sys,os
def check_component(path,base):
    lexical=Path(path)
    if lexical.is_symlink() or (hasattr(lexical,'is_junction') and lexical.is_junction()):raise ValueError('links are not supported in inbox')
    actual=lexical.resolve(strict=True)
    if not actual.is_relative_to(base.resolve(strict=True)):raise ValueError('not an inbox file')
    return actual
def inventory(root):
    known=set();clusters=set();old={}
    for f in root.glob('*/study.json'):
        s=read(f)
        known.update(s['canonical']);clusters.update(s.get('clusters',[]))
        if (f.parent/'request.json').exists():old[read(f.parent/'request.json')['digest']]=f.parent
    return known,clusters,old
def ingest(root,inbox):
    known,clusters,old=inventory(root)
    queue=[];checks=[]
    if not inbox.exists():return queue,checks
    if inbox.is_symlink() or inbox.is_junction():raise ValueError('inbox must be a real directory')
    for f in sorted(inbox.iterdir()):
        if f.name.startswith('.') or not f.is_dir():continue
        try:
            item=check_component(f,inbox)
            ready=item/'READY'
            if not ready.is_file():continue
            check_component(ready,inbox)
            inputs=[check_component(item/n,inbox) for n in ('development.jsonl','audit.jsonl')]
            if not all(p.is_file() for p in inputs):raise ValueError('expected regular input files')
            if any(p.stat().st_size>8*1024**2 for p in inputs):raise ValueError('batch size limit is 8MiB per file')
            sig=digest([sha(p) for p in inputs]);name=identifier(f.name)
            if sig in old:
                if not (old[sig]/'complete.json').is_file():queue.append(old[sig])
                checks.append(dict(batch=name,digest=sig,status='known',study=old[sig].name));continue
            dev,audit=([schema(r) for r in rows(p)] for p in inputs)
            if digest([sha(p) for p in inputs])!=sig:raise ValueError('inputs changed during intake')
            if any(any(ord(c)<32 for c in r['cluster']+r['id']) for r in dev+audit):raise ValueError('invalid control character in metadata')
            if {identifier(r['cluster']) for r in dev+audit}&clusters:raise ValueError('a previously registered family was submitted again')
            home=create_batch(root,dev,audit,known)
            save(home/'request.json',dict(when=now(),digest=sig,batch=name))
            known,clusters,old=inventory(root)
            queue.append(home);checks.append(dict(batch=name,status='new',study=home.name))
        except Exception as err:
            checks.append(dict(batch=identifier(f.name),status='rejected',reason=type(err).__name__,detail=str(err)[:160] if type(err) is ValueError else 'invalid or missing data'))
    return queue,checks
def cycle(root,deadline,*,inbox=None,default=True,max_new=100):
    low_priority();root=Path(root);root.mkdir(exist_ok=True,parents=True)
    with single_lock(root/'dispatcher.lock'):
        rounds=root/'renewal';rounds.mkdir(exist_ok=True)
        j=Journal(root/'controller_history')
        todo=[]
        if default and not list(rounds.glob('*/study.json')):
            h=run_builtin(rounds);todo.append(h)
        for d in sorted(rounds.glob('*/study.json')):
            if not (d.parent/'complete.json').exists():todo.append(d.parent)
        q,checks=ingest(rounds,Path(inbox or ROOT/'inbox'));todo.extend(q)
        todo=list(dict.fromkeys(todo))
        previous=read(root/'intake.json')['checks'] if (root/'intake.json').exists() else []
        if previous!=checks or not (root/'intake.json').exists():
            for v in checks:
                if v['status']!='known' and v not in previous:j.add('inbox',**v)
            save(root/'intake.json',dict(when=now(),checks=checks))
        for h in todo:
            if (root/'STOP').exists() or check_stop(deadline):return 'paused'
            j.add('start',study=h.name)
            monitor(root/'controller_history',dict(phase='research',pid=os.getpid(),study=h.name))
            try:
                if read(h/'study.json')['builtin'] or (h/'inputs.json').exists():
                    lone=h/'audit_predictions.jsonl'
                    if lone.is_file() and not (h/'audit_commit.json').exists():
                        if (h/'complete.json').exists():raise ValueError('missing audit seal')
                        os.replace(lone,h/'interrupted_predictions.jsonl')
                    phase=run_study(h,deadline,max_new)
                else:
                    from .stream import run
                    phase=run(h,deadline,max_new)
                j.add('end',study=h.name,status=phase)
                if phase=='paused':
                    monitor(root/'controller_history',dict(phase='paused',study=h.name));return phase
            except Exception as err:
                j.add('failure',study=h.name,kind=type(err).__name__)
                monitor(root/'controller_history',dict(phase='error',study=h.name))
                raise
        result='rejected_input' if any(r['status']=='rejected' for r in checks) else 'waiting_for_new_data'
        monitor(root/'controller_history',dict(phase=result,studies=len(list(rounds.glob('*/complete.json')))))
        return result

