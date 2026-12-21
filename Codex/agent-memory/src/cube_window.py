"""Observe and gate a real guest read in the rollback-to-resynchronization window."""
import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cube_runtime import Cube, Local
from event_protocol import EventLogger, load_events
from freeze_dense import ROOT,digest
from measure_hybrid import check
from measure_repairs import initial
from publication import PublicationGate,IncompleteEdit,fingerprint
from semantic_memory import Store


class Guest:
    def __init__(self,box):
        self.box=box

    async def read(self):
        return await asyncio.to_thread(self.box.read,"state")

    async def replace_all(self,value):
        await asyncio.to_thread(self.box.write,"state",value)


def states(case):
    mem=initial(case,EventLogger())
    before=json.loads(json.dumps(mem.export()))
    if case["replacement"] is None:
        mem.forget(case["target"])
    else:
        mem.correct(case["target"],case["replacement"],"selective")
    return before,mem


async def trial(case,box,folder,log):
    before,mem=states(case)
    guest=Guest(box)
    await guest.replace_all(before)
    await asyncio.to_thread(box.checkpoint)
    check(await guest.read()==before,"Resume")
    host=folder/"authority.sqlite"
    journal=folder/"visibility.sqlite"
    mem.save_main(host)
    current=json.loads(json.dumps(mem.export()))
    await guest.replace_all(current)
    gate=PublicationGate(guest,journal,"guest")
    await gate.initialize()
    old,observed=await gate.capture()
    check(observed==current,"Pre-rollback")
    open_window,done=asyncio.Event(),asyncio.Event()
    published=[]

    async def recovery_agent():
        await asyncio.to_thread(box.rollback)
        log.emit("agent","rollback.window.open",{})
        open_window.set()
        await done.wait()
        authoritative=Store.load_main(host,EventLogger()).export()
        await gate.resync(authoritative)
        log.emit("agent","rollback.window.closed",{})

    async def reading_agent():
        await open_window.wait()
        raw=await guest.read()
        check(raw==before and raw!=current,"Old state not observed")
        log.emit("agent","guest.direct.observed",dict(digest=fingerprint(raw)))
        try:
            await gate.capture()
        except IncompleteEdit:
            log.emit("agent","guest.read.refused",{})
        else:
            raise ValueError("Stale guest view escaped")
        try:
            await gate.publish(old,lambda:published.append("during"))
        except IncompleteEdit:
            log.emit("agent","guest.publish.refused",{})
        else:
            raise ValueError("Missing rejection in rollback window")
        try:
            await gate.resync(raw)
        except IncompleteEdit:
            log.emit("agent","guest.stale_resync.refused",{})
        else:
            raise ValueError("Stale checkpoint accepted")
        done.set()

    async with asyncio.TaskGroup() as pool:
        pool.create_task(recovery_agent())
        pool.create_task(reading_agent())
    fresh,state=await gate.capture()
    check(state==current and {k:n["text"] for k,n in state.items()}==case["expected"],"Final state")
    check(not await gate.publish(old,lambda:published.append("late")),"Delayed write")
    check(await gate.publish(fresh,lambda:published.append("fresh")) and published==["fresh"],"Fresh write")
    log.emit("evaluation","window.verified",dict(final=fingerprint(state),publications=published,revision=fresh[1]))


def verify(folder, *, allow_create_failure=False):
    events=load_events(folder/"events.jsonl")
    cases_file=ROOT/"retraction/cases.jsonl"
    h=events[0]["payload"]
    complete=events[-1]["event_type"]=="benchmark.completed"
    stopped_on_resume=any(e["event_type"]=="cube.resume.failed" for e in events)
    check(h["cases"]==digest(cases_file) and (complete or
          (allow_create_failure and (events[-1]["event_type"]=="cube.create.failed" or stopped_on_resume))), "Window run")
    cases=list(map(json.loads,cases_file.read_text(encoding="utf8").splitlines()))[h["start"]:h["start"]+h["count"]]
    if not complete:
        finished=[e["payload"]["case_id"] for e in events if e["event_type"]=="window.verified"]
        check(finished==[c["case_id"] for c in cases[:len(finished)]] and
              len(finished)<len(cases) and cases[len(finished)]["case_id"]==events[-1]["payload"]["case_id"],
              "Invalid failed suffix")
        suffix=[e["event_type"] for e in events if e["payload"].get("case_id")==events[-1]["payload"]["case_id"]]
        if stopped_on_resume:
            check([e for e in suffix if e.endswith(".failed")]==["cube.resume.failed"] and
                  suffix[-4:]==["cube.kill.started","cube.kill.completed","cube.delete_snapshot.started",
                                "cube.delete_snapshot.completed"] and "cube.rollback.started" not in suffix,
                  "Unclean resume failure")
        else:
            check(suffix==["cube.config","cube.create.started","cube.create.failed"],"Partial sandbox run")
        cases=cases[:len(finished)]
    ids=set()
    for case in cases:
        block=[e for e in events if e["payload"].get("case_id")==case["case_id"]]
        types=[e["event_type"] for e in block]
        flags=["rollback.window.open","guest.direct.observed","guest.read.refused","guest.publish.refused",
               "guest.stale_resync.refused","rollback.window.closed","window.verified"]
        if h["runtime"]=="cube":
            flags=["cube."+op+".completed" for op in ("create","snapshot","pause","resume","rollback")]+flags+[
                "cube.kill.completed","cube.delete_snapshot.completed"]
            identities={e["payload"]["sandbox_id"] for e in block if e["payload"].get("sandbox_id")}
            check(len(identities)==1 and not ids&identities,"Sandbox identity")
            ids.update(identities)
            check(len({e["payload"]["snapshot_id"] for e in block if e["payload"].get("snapshot_id")})==1,
                  "Snapshot identity")
        check([name for name in types if name in flags]==flags,"Interleaving")
        during=types[types.index("rollback.window.open"):types.index("rollback.window.closed")]
        check(during.count("tool.read.completed")==4 and during.count("tool.write.completed")==1,"Guest I/O")
        before,mem=states(case)
        check(block[types.index("guest.direct.observed")]["payload"]["digest"]==fingerprint(before),"Stale content")
        info=block[types.index("window.verified")]["payload"]
        check(info["final"]==fingerprint(mem.export()) and info["revision"]==2 and
              info["publications"]==["fresh"],"Committed content")
    if complete:
        check(len(cases)==events[-1]["payload"]["n"]==h["count"],"Question range")
    return dict(runtime=h["runtime"],trials=len(cases),stale_observed=len(cases),refused=len(cases),
                recovered=len(cases),late_rejected=len(cases))


def consolidate(root, names):
    counts=[]
    cases=[]
    seen=set()
    for name in names:
        folder=root/name
        result=verify(folder,allow_create_failure=True)
        ev=load_events(folder/"events.jsonl")
        check(ev[0]["run_id"] not in seen and result["runtime"]=="cube","Repeated run")
        seen.add(ev[0]["run_id"])
        done=[e["payload"]["case_id"] for e in ev if e["event_type"]=="window.verified"]
        fail=sum(e["event_type"]=="cube.create.failed" for e in ev)
        resume_fail=sum(e["event_type"]=="cube.resume.failed" for e in ev)
        check(len(done)==result["trials"] and sum(e["event_type"]=="cube.create.started" for e in ev)
              ==len(done)+fail+resume_fail,"Missing creation event")
        cases.extend(done)
        counts.append(dict(folder=name,completed=done,create_failures=fail,resume_failures=resume_fail,
                           sha256=digest(folder/"events.jsonl")))
    planned=["correct-06","forget-06","correct-07","forget-07"]
    check(cases==planned[:len(cases)],"Unexpected or duplicate completion")
    return dict(planned=planned,completed=cases,missing=planned[len(cases):],trials=len(cases),
                create_failures=sum(x["create_failures"] for x in counts),
                resume_failures=sum(x["resume_failures"] for x in counts),runs=counts)


def audit_windows(root, verify_saved=True):
    folders=[p for p in root.glob("window_cube*") if p.is_dir() and (p/"events.jsonl").exists()]
    folders.sort(key=lambda p:load_events(p/"events.jsonl")[0]["timestamp_ms"])
    merged=consolidate(root,[p.name for p in folders])
    for name in ("window_local","window_local_fenced"):
        folder=root/name
        local=verify(folder)
        check(local==json.loads((folder/"summary.json").read_text(encoding="utf8")) and
              local["trials"]==24,"Local coverage")
    path=root/"window_results.json"
    if verify_saved:
        check(merged==json.loads(path.read_text(encoding="utf8")),"Incorrect Cube totals")
    else:
        with path.open("x",encoding="utf8") as out:
            json.dump(merged,out,indent=2)
    return {k:v for k,v in merged.items() if k!="runs"}


async def run(a):
    path=ROOT/"retraction/cases.jsonl"
    cases=list(map(json.loads,path.read_text(encoding="utf8").splitlines()))
    check(0<=a.start<a.start+a.count<=len(cases),"Case range")
    a.output.mkdir(exist_ok=False,parents=True)
    log=EventLogger(a.output/"events.jsonl")
    log.emit("benchmark","benchmark.started",dict(runtime=a.runtime,start=a.start,count=a.count,cases=digest(path)))
    cls=Cube if a.runtime=="cube" else Local
    for case in cases[a.start:a.start+a.count]:
        log.context=dict(case_id=case["case_id"],runtime=a.runtime)
        with cls(log) as box,TemporaryDirectory() as temp:
            await trial(case,box,Path(temp),log)
        print(case["case_id"],flush=True)
    log.context={}
    log.emit("benchmark","benchmark.completed",dict(n=a.count))
    summary=verify(a.output)
    (a.output/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    print(summary)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--runtime",choices=("local","cube"),default="local")
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--count",type=int,default=24)
    p.add_argument("--output",type=Path,required=True)
    asyncio.run(run(p.parse_args()))
