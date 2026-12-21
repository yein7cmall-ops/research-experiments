"""Standalone differential cases for the memory state machine. Standard library only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Event

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
SRC = ROOT / "src"
TESTS = []


def register(group):
    def add(fn):
        TESTS.append((group, fn))
        return fn
    return add


def check(condition, reason):
    if not condition:
        raise AssertionError(reason)


def refused(attempt):
    try:
        result = attempt()
    except (ValueError, TypeError, RuntimeError):
        return True
    return result is False


def make():
    s = Store(EventLogger())
    s.write("A/date", "10")
    s.write("A/owner", "Mina")
    s.write("B/date", "10")
    s.write("A/summary", "By {0}", ["A/date"])
    s.write("A/mail", "{0} for {1}", ["A/summary", "A/owner"])
    s.write("B/summary", "By {0}", ["B/date"])
    return s


def verify_graph(s, branch="main"):
    state = s.export(branch)
    for k, record in state.items():
        refs = tuple((p, state[p]["version"]) for p in record["parents"])
        check(refs == record["provenance"], "stale parent version in "+k)
        if refs and record["template"] is not None:
            text = record["template"].format(*(state[p]["text"] for p, _ in refs))
            check(record["text"] == text, "out-of-date template output in "+k)
    return state


@register("scope")
def archive_to_main():
    s = make()
    s.fork("archive")
    t = s.read_inputs(["A/date"], "archive")
    check(refused(lambda: s.publish_answer("A/out","Archive only",t)), "archive token published on main")
    check("A/out" not in s.retrieve("A"), "wrong branch was changed")
    check(s.publish_answer("A/out","Archive only",t, "archive"), "correct archive token rejected")


@register("scope")
def main_to_archive():
    s = make()
    s.fork("archive")
    t = s.read_inputs(["A/date"])
    check(refused(lambda: s.publish("A/out","By 10","By {0}",t,"archive")), "main token published on archive")
    check(s.publish("A/out","By 10","By {0}",t), "correct main token rejected")


@register("scope")
def unrelated_store():
    a, b = make(), make()
    token = a.read_inputs(["A/date","A/owner"])
    check(refused(lambda: b.publish_answer("A/out","Other workspace",token)), "foreign store capture accepted")
    check(a.publish_answer("A/out","Correct workspace",token), "owner capture rejected")


@register("scope")
def post_reload():
    a = make()
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)/"host.sqlite"
        a.save_main(p)
        token = a.read_inputs(["A/mail"])
        b = Store.load_main(p,EventLogger())
        check(refused(lambda: b.publish_answer("A/out","Earlier process",token)), "pre-restart write accepted")
        check(b.publish_answer("A/out","Fresh process",b.read_inputs(["A/mail"])), "post-restart write rejected")


@register("scope")
def live_query_collision():
    docs = ["date owner", "unrelated"]
    a, b = LiveView("date",docs,EventLogger(),k=1), LiveView("owner",docs,EventLogger(),k=1)
    context, token = a.capture()
    check(context == b.capture()[0], "construction did not yield equal contexts")
    check(refused(lambda: b.publish("day ten",token)), "one query populated another query's cached answer")
    check(b.publish("Mina",b.capture()[1]), "current query token rejected")


@register("scope")
def identical_snapshot_fences_old_token():
    s = make()
    t = s.read_inputs(["A/mail"])
    s.restore(s.export())
    check(refused(lambda: s.publish_answer("A/out","before restore",t)), "restore reused an in-flight token")
    check(s.publish_answer("A/out","after restore",s.read_inputs(["A/mail"])), "post-restore token rejected")


@register("restore")
def divergent_snapshot_resurrects_withdrawal():
    s = make()
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)/"host.sqlite"
        s.save_main(p)
        stale = Store.load_main(p,EventLogger())
        stale.correct("A/date","27","selective")
        stale.correct("A/date","10","selective")
        s.forget("A/date")
        s.save_main(p)
        previous = s.export()
        denied = refused(lambda: s.restore(stale.export()))
        s.save_main(p)
        durable = Store.load_main(p,EventLogger()).export()
        check(denied and durable == previous, "withdrawn fact and descendants reappeared in SQLite")


@register("restore")
def divergent_branch_overrides_correction():
    s = make()
    s.fork("archive")
    s.correct("A/date","27","selective")
    s.correct("A/date","11","selective","archive")
    s.correct("A/date","10","selective","archive")
    before = s.export()
    check(refused(lambda: s.restore(s.export("archive"))) and s.export()==before,
          "higher fork revision rewound main")


@register("restore")
def rollback_reuses_removed_version():
    s = make()
    earlier = s.export()
    s.write("A/later","new")
    token = s.read_inputs(["A/later"])
    s.restore(earlier, allow_missing=True)
    s.write("A/later","new")
    check(s.export()["A/later"]["version"]>1, "rollback reused a dropped version")
    check(refused(lambda: s.publish_answer("A/out","late",token)), "rollback admitted prior-generation capture")


@register("restore")
def branch_inherits_tombstone():
    s = make()
    s.forget("A/date")
    s.fork("continuation")
    s.write("A/date","10",branch="continuation")
    check(s.export("continuation")["A/date"]["version"]==2,"reintroduced branch source reused v1")
    check(s.retrieve("A")=={"A/owner":"Mina"}, "branch write changed main")


@register("restore")
def trusted_reintroduction():
    s = make()
    s.forget("A/date")
    s.write("A/date","27")
    s.write("A/summary","By {0}",["A/date"])
    with tempfile.TemporaryDirectory() as root:
        p=Path(root)/"host.sqlite"
        s.save_main(p)
        replica=Store.load_main(p,EventLogger())
        check(verify_graph(replica)==s.export(),"checkpoint rejected a valid reintroduction")
        replica.correct("A/date","30","selective")
        check(replica.retrieve("A")["A/summary"]=="By 30","restored index not connected")


@register("restore")
def stale_writer_cannot_overwrite():
    s = make()
    with tempfile.TemporaryDirectory() as root:
        p=Path(root)/"host.sqlite"
        s.save_main(p)
        other=Store.load_main(p,EventLogger())
        s.forget("A/date")
        s.save_main(p)
        other.correct("A/date","16","selective")
        other.correct("A/date","17","selective")
        check(refused(lambda: other.save_main(p)),"stale writer overwrote host commit")
        check(Store.load_main(p,EventLogger()).export()==s.export(),"host commit changed despite refusal")


@register("input")
def null_text():
    s = make()
    check(refused(lambda: s.write("A/null",None)),"null source admitted, cannot be forgotten")


@register("input")
def mutable_text():
    s = make()
    a = ["old"]
    check(refused(lambda: s.write("A/mutable",a)),"mutable source aliases external state")


@register("input")
def invalid_snapshot_revision():
    image = make().export()
    for bad in (True, 1.5):
        image["A/mail"]["version"] = bad
        s=Store(EventLogger())
        check(refused(lambda: s.restore(image)) and not s.export(), "nonintegral or Boolean revision admitted")


@register("callback")
def reentrant_withdrawal():
    s = make()
    prior = s.export()
    def generator(k,f,args):
        if k=="A/summary":
            s.forget("B/date")
        return f.format(*args)
    denied=refused(lambda:s.correct("A/date","27","selective",generate=generator))
    check(denied and s.export()==prior, "nested withdrawal silently overwritten by outer commit")
    s.correct("A/date","27","selective")
    s.forget("B/date")
    check(s.retrieve("B")=={},"subsequent edit failed after rejected reentry")


@register("callback")
def reentrant_creation():
    s = make()
    prior = s.export()
    def generator(k,f,args):
        if k=="A/summary":
            s.write("B/todo","Created during generation")
        return f.format(*args)
    denied=refused(lambda:s.correct("A/date","27","selective",generate=generator))
    check(denied and s.export()==prior, "acknowledged nested creation lost on return")


@register("callback")
def reentrant_publication():
    s = make()
    t = s.read_inputs(["B/date"])
    prior = s.export()
    def generator(k,f,args):
        if k=="A/summary":
            s.publish_answer("B/out","read by separate task",t)
        return f.format(*args)
    denied=refused(lambda:s.correct("A/date","27","selective",generate=generator))
    check(denied and s.export()==prior,"acknowledged nested publication lost on return")
    check(s.publish_answer("B/out","after transaction",t),"valid unrelated handle destroyed")


@register("callback")
def callback_read_observes_last_commit():
    s = make()
    old=s.export()
    seen=[]
    def generator(k,f,args):
        seen.append(s.export()==old)
        return f.format(*args)
    s.correct("A/date","27","selective",generate=generator)
    check(seen==[True,True],"partial view was visible during generation")
    check(verify_graph(s)["A/mail"]["text"]=="By 27 for Mina","invalid callback commit")


@register("preservation")
def independent_same_value():
    s = make()
    token=s.read_inputs(["B/date","B/summary"])
    before=s.export()
    s.correct("A/date","27","selective")
    s.forget("A/date")
    check(s.publish_answer("B/out","Still due on the tenth",token),"unrelated edits invalidated a valid read")
    check(all(s.export()[k]==before[k] for k in ("B/date","B/summary")),"unrelated version changed")
    verify_graph(s)


@register("preservation")
def branch_only_edit():
    s = make()
    s.fork("draft")
    token=s.read_inputs(["A/date"])
    s.correct("A/date","27","selective","draft")
    check(s.publish_answer("A/out","unchanged on main",token),"other branch invalidated a valid read")
    check("A/out" not in s.retrieve("A","draft"),"main output visible in draft")


@register("preservation")
def mixed_parent_and_repeated_input():
    s = make()
    s.write("A/twice","{0} {1}",["A/date","A/date"])
    token=s.read_inputs(["A/twice","A/owner","B/date"])
    check(s.publish_answer("A/opaque","mixed",token),"initial answer rejected")
    s.write("A/forward","Fwd: {0}",["A/opaque"])
    s.fork("audit")
    archived=s.export("audit")
    s.forget("A/date")
    check(s.retrieve("A")=={"A/owner":"Mina"},"dependent output survived withdrawal")
    check(s.retrieve("B")=={"B/date":"10","B/summary":"By 10"},"independent branch lost content")
    check(s.export("audit")==archived,"historical branch changed")
    check(refused(lambda:s.publish_answer("A/late","mixed",token)),"late mixed output accepted")
    verify_graph(s)


@register("preservation")
def unrelated_retrieval_update():
    view=LiveView("red", ["red","background","other"],EventLogger(),k=1)
    docs,token=view.capture()
    changed,_=view.change(1,"ordinary")
    check(not changed and view.capture()[0]==docs,"unchanged context falsely invalidated")
    check(view.publish("red remains",token),"unrelated edit discarded valid retrieval result")


@register("interleaving")
def slow_reader_vs_edits():
    for action in ("unrelated","revoke","restore","correct","same"):
        s=make()
        ready,done=Event(),Event()
        def agent():
            t=s.read_inputs(["A/mail"])
            ready.set()
            check(done.wait(10),"writer stalled")
            return s.publish_answer("A/late","The tenth",t)
        with ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(agent)
            check(ready.wait(10),"reader stalled")
            try:
                if action=="unrelated":
                    s.forget("B/date")
                elif action=="revoke":
                    s.forget("A/date")
                elif action=="restore":
                    s.restore(s.export())
                elif action=="correct":
                    s.correct("A/date","27","selective")
                else:
                    s.correct("A/date","10","selective")
            finally:
                done.set()
            check(job.result(timeout=10)==(action in ("unrelated","same")), "unexpected late writer decision in "+action)


def execute(source):
    global Store, LiveView, EventLogger
    sys.path[:0]=[str(source),str(SRC)]
    from semantic_memory import Store
    from live_view import LiveView
    from event_protocol import EventLogger
    modules=("semantic_memory","event_protocol","live_view","impact_index")
    hashes={name:hashlib.sha256(Path(sys.modules[name].__file__).read_bytes()).hexdigest() for name in modules}
    results=[]
    for group, fn in TESTS:
        try:
            fn()
        except Exception as err:
            results.append(dict(group=group,case=fn.__name__,passed=False,error=type(err).__name__,detail=str(err)))
        else:
            results.append(dict(group=group,case=fn.__name__,passed=True))
    return dict(source_sha256=hashes,tests=len(results),passed=sum(r["passed"] for r in results),results=results)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,default=SRC)
    p.add_argument("--output",type=Path)
    p.add_argument("--verify",type=Path)
    args=p.parse_args()
    report=execute(args.source.resolve(strict=True))
    if args.output:
        with args.output.open("x",encoding="utf8") as f:
            json.dump(report,f,indent=2)
    if args.verify:
        check(json.loads(args.verify.read_text(encoding="utf8"))==report,"Regression report changed")
    print(report["passed"],"/",report["tests"])
    for row in report["results"]:
        if not row["passed"]:
            print(row["case"],row["detail"])
    if report["passed"]!=report["tests"]:
        raise SystemExit(1)
