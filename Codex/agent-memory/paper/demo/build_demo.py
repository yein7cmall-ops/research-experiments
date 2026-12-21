"""Rebuild index.html from the archived rollback experiment. Python 3.11+, offline.

Run from any directory with python path/to/paper/demo/build_demo.py.
Only the local memory store and event format are imported. No runtime or model is started.
"""
from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = ROOT / "retraction"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
from event_protocol import EventLogger, load_events
from publication import fingerprint
from semantic_memory import Store


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def states(case):
    """Mirror the text-only preparation in src/cube_window.py, with no Cube imports."""
    store = Store(EventLogger())
    for key, text in case["facts"].items():
        store.write(key, text)
    for key, item in case["derived"].items():
        store.write(key, item["template"], item["parents"])
        require(store.branches["main"][key].text == item["text"], "Template mismatch")
    store.fork("audit")
    before = store.export()
    if case["replacement"] is None:
        store.forget(case["target"])
    else:
        store.correct(case["target"], case["replacement"], "selective")
    after = store.export()
    require({k: v["text"] for k, v in after.items()} == case["expected"], "Unexpected semantic state")
    return before, after


ORDER = ["cube.create.completed", "cube.snapshot.completed", "cube.pause.completed",
         "cube.resume.completed", "cube.rollback.completed", "rollback.window.open",
         "guest.direct.observed", "guest.read.refused", "guest.publish.refused",
         "guest.stale_resync.refused", "rollback.window.closed", "window.verified",
         "cube.kill.completed", "cube.delete_snapshot.completed"]


def completed_case(case, block, attempt):
    task = case["case_id"]
    types = [e["event_type"] for e in block]
    require([t for t in types if t in ORDER] == ORDER, f"Unexpected order in {task}")
    by_type = {e["event_type"]: e for e in block}
    require(by_type["cube.config"]["payload"]["sdk"] == "0.9.0", "SDK mismatch")
    start, end = [types.index("rollback.window." + s) for s in ("open", "closed")]
    during = block[start:end]
    reads = [e for e in during if e["event_type"] == "tool.read.completed"]
    writes = [e for e in during if e["event_type"] == "tool.write.completed"]
    require(len(reads) == 4 and len(writes) == 1 and
            reads[0]["seq"] + 1 == by_type["guest.direct.observed"]["seq"], "Window I/O mismatch")
    old, current = states(case)
    verified = by_type["window.verified"]["payload"]
    require(fingerprint(old) == by_type["guest.direct.observed"]["payload"]["digest"] and
            fingerprint(current) == verified["final"] and old != current, f"State digests differ in {task}")
    require(verified["revision"] == 2 and verified["publications"] == ["fresh"], "Publication mismatch")
    project = case["target"].split("/")[0]
    same = [k for k,v in case["facts"].items() if k != case["target"] and v == old[case["target"]]["text"]]
    require(len(same) == 1 and same[0].startswith("Birch-"), "Expected exactly one matching date")
    related = [case["target"]] + [project + "/" + k for k in ("summary", "email", "plan")]
    require({k for k in old if old[k] != current.get(k)} == set(related), "Unexpected dependent records")
    require(case["derived"][project + "/email"]["parents"] == [project + "/summary", project + "/owner"],
            "Unexpected email dependency")
    other = same[0].split("/")[0]
    keys = related + [same[0], other + "/draft"]
    rows = [[old[k]["text"], current.get(k, {}).get("text")] for k in keys]
    offline = bool(by_type["cube.create.completed"]["payload"].get("offline"))
    require(offline == task.endswith("07"), "Network setting mismatch")
    time0 = by_type["rollback.window.open"]["timestamp_ms"]
    return dict(task=task, attempt=attempt, project=project, other=other, rows=rows,
                offline=offline, advanceFirst=(task == "forget-07"),
                unchanged=len(old) - len(related),
                latency=[by_type[t]["payload"]["latency_ms"] for t in ORDER[:5]]
                        + [reads[0]["payload"]["latency_ms"], writes[0]["payload"]["latency_ms"]],
                offset=[by_type[t]["timestamp_ms"]-time0 for t in ORDER[5:12]])


def collect():
    summary = json.loads((DATA / "window_results.json").read_text(encoding="utf-8"))
    cases_path = DATA / "cases.jsonl"
    cases = {c["case_id"]: c for c in map(json.loads, cases_path.read_text(encoding="utf-8").splitlines())}
    tasks = ["correct-06", "forget-06", "correct-07", "forget-07"]
    require(summary["planned"] == summary["completed"] == tasks and not summary["missing"], "Incomplete plan")
    trials, attempts, seen = [], [], set()
    for run in summary["runs"]:
        path = DATA / run["folder"] / "events.jsonl"
        require(digest(path) == run["sha256"], "Trace hash mismatch")
        events = load_events(path)
        require(events[0]["payload"]["cases"] == digest(cases_path) and
                events[0]["payload"]["runtime"] == "cube" and events[0]["run_id"] not in seen, "Trace header")
        seen.add(events[0]["run_id"])
        configs = [e["payload"]["case_id"] for e in events if e["event_type"] == "cube.config"]
        require(len(configs) == len(set(configs)), "Repeated case within a trace")
        result = []
        for task in configs:
            require(task in tasks, "Unknown case")
            block = [e for e in events if e["payload"].get("case_id") == task]
            types = [e["event_type"] for e in block]
            require(types.count("cube.create.started") == 1, "Missing attempt")
            outcomes = [t for t in types if t in ("cube.create.failed", "cube.resume.failed", "window.verified")]
            require(len(outcomes) == 1, "Attempt needs one outcome")
            status = {"cube.create.failed": 0, "cube.resume.failed": 1, "window.verified": 2}[outcomes[0]]
            attempts.append([tasks.index(task), status])
            result.append(status)
            if status == 2:
                trials.append(completed_case(cases[task], block, len(attempts)))
            else:
                require("cube.rollback.started" not in types, "Failure after rollback")
        require(run["completed"] == [t for t,s in zip(configs,result) if s == 2] and
                run["create_failures"] == result.count(0) and run["resume_failures"] == result.count(1),
                "Trace tally mismatch")
    counts = [sum(s == i for t,s in attempts) for i in range(3)]
    require([x["task"] for x in trials] == tasks and counts == [15,2,4] ==
            [summary[k] for k in ("create_failures","resume_failures","trials")], "Check published totals")
    return dict(cases=trials, attempts=attempts, counts=counts)


def build():
    payload = json.dumps(collect(), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    output = PAGE.replace("__ARCHIVE__", payload)
    (HERE / "index.html").write_text(output, encoding="utf-8", newline="\n")
    print("Offline demo checked and rebuilt.")


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>回滚后，旧记忆还能读到吗？ | Cube Sandbox 本地实验</title>
<style>
:root{--ink:#142C43;--teal:#00766F;--dim:#506579;--paper:#fff;--line:#d6e1e6;--mist:#f2f6f8;--sea:#e5f5f1;--rust:#a83f20;--warm:#fff1e9;--mono:"Cascadia Mono",Consolas,"SFMono-Regular",monospace}
*{box-sizing:border-box}
body{margin:0;background:var(--mist);color:var(--ink);font:16px/1.5 "Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums}
button{font:inherit;color:inherit;cursor:pointer;background:none;border:0;padding:0;touch-action:manipulation}
button:focus-visible,summary:focus-visible{outline:3px solid #d68a18;outline-offset:3px}
button:hover:not([aria-pressed=true]):not([aria-selected=true]){background:#e5eff2}
h1,h2,h3,p{margin:0}b,strong{font-weight:650}svg{flex:none;display:block}
.wrap{width:min(1216px,93%);margin:auto}
header{background:var(--ink);color:white}
header .wrap,.row,.brand,.meta,.rail,.tag,.foot,.context,.hint,.path-title,.topline,.panelhead,.timings,.metrics,.tabs,.actions{display:flex;align-items:center}
header .wrap,.row,.context,.foot,.topline,.panelhead,.metrics{justify-content:space-between}
header .wrap{min-height:54px;gap:20px}
.brand{gap:12px;font-size:15px;font-weight:600;letter-spacing:.2px}
.brand svg{color:#6de1cb}
.meta{gap:16px;font-size:14px;color:#d8e6ef}
.tag{gap:7px;color:#a1f0db;font-weight:600}
.tag:before{content:"";width:7px;height:7px;border:1.5px solid currentColor;border-radius:50%}
main{padding:22px 0 28px}
.topline{gap:20px;flex-wrap:wrap;margin-bottom:16px}
h1{font-size:clamp(26px,2.4vw,36px);letter-spacing:-.7px;line-height:1.3}
.tasks{display:flex;gap:3px;padding:4px;border:1px solid var(--line);background:white;border-radius:10px}
.tasks button{font-size:15px;padding:8px 15px;border-radius:6px;font-weight:600;white-space:nowrap}
.tasks button[aria-pressed=true]{background:var(--ink);color:white}
.context{gap:18px;margin:0 0 15px}
.context p{font-size:17px}
.context strong{color:var(--teal)}
.context .right{color:var(--dim);font-size:14px;white-space:nowrap}
.sheet{background:white;border:1px solid var(--line);border-radius:14px;overflow:hidden}
.rail{padding:12px 20px;gap:16px;background:#f9fbfc;border-bottom:1px solid var(--line)}
.stages{display:grid;grid-template-columns:repeat(4,1fr);gap:22px;flex:1}
.stages button{display:flex;align-items:center;justify-content:center;gap:10px;position:relative;min-height:43px;border-radius:7px;font-weight:600;color:var(--dim)}
.stages button:not(:last-child):after{content:"";position:absolute;right:-14px;width:7px;height:7px;border-right:1.8px solid #8499a8;border-top:1.8px solid #8499a8;transform:rotate(45deg)}
.num{font:600 14px/24px var(--mono);width:25px;height:25px;border:1px solid #b9c8d3;border-radius:50%;text-align:center;flex:none}
.stages button[aria-pressed=true]{background:var(--teal);color:white}
.stages button[aria-pressed=true] .num{background:white;color:var(--teal);border-color:white}
.actions{gap:6px;border-left:1px solid var(--line);padding-left:16px}
.actions button{display:grid;place-items:center;width:41px;height:41px;border-radius:7px;background:white;border:1px solid #cbd9e2}
.actions button:disabled{color:#9aaab4;cursor:default;background:#f1f5f7}
.paths{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:20px 0}
.path{padding:0 clamp(18px,2.2vw,34px)}
.path+.path{border-left:1px solid var(--line)}
.path-title{gap:9px;font-size:16px;font-weight:600;color:var(--dim)}
.path-title svg{width:21px;height:21px}
.value{display:flex;align-items:center;flex-wrap:wrap;gap:10px;min-height:51px;margin:5px 0}
.value b{font-size:clamp(25px,2.25vw,35px);letter-spacing:-.5px;line-height:1.25}
.pill{font-size:13px;line-height:1.6;background:#eef3f6;padding:2px 8px;border-radius:5px;color:var(--dim);font-weight:600;white-space:nowrap}
.path p{font-size:15px;color:var(--dim);min-height:1.5em}
.warn .value,.warn .pill,.old{color:var(--rust)}
.warn .pill,.bad{background:var(--warm)}
.ok .value,.ok .pill,.kept{color:var(--teal)}
.ok .pill,.good{background:var(--sea)}
.hint{margin:0 22px 18px;gap:10px;padding:11px 15px;background:#eaf3f6;border-radius:7px;color:#24455b;font-size:15px}
.hint svg{color:var(--teal)}
.metrics{margin:16px 0;gap:15px;font-size:15px}
.metrics .attempt-note{color:var(--dim)}
.metrics b{font-size:20px;margin-right:4px}
.metrics button{display:flex;align-items:center;gap:6px;padding:5px 9px;border-radius:6px;color:var(--teal);font-weight:600;white-space:nowrap}
.tabs{gap:24px;padding:0 24px;border-bottom:1px solid var(--line)}
.tabs button{padding:13px 5px 11px;font-weight:600;color:var(--dim);border-bottom:3px solid transparent}
.tabs button[aria-selected=true]{color:var(--teal);border-color:var(--teal)}
.panel{padding:16px 26px 18px}
.panelhead{gap:10px;margin-bottom:10px}
.panelhead h2{font-size:17px}
.sub,.foot,.timings small{font-size:14px;color:var(--dim)}
table{width:100%;border-spacing:0;border-collapse:collapse;text-align:left;table-layout:fixed;font-size:15px}
th,td{padding:7px 13px;overflow-wrap:anywhere;border-bottom:1px solid #e3ebef;vertical-align:middle}
thead th{background:#eef4f6;color:#425a6d;font-weight:600;font-size:14px}
tbody th{font-weight:550}
tr:last-child>*{border-bottom:0}
.diff thead th:nth-child(1){width:21%}.diff thead th:nth-child(4){width:16%}
.diff tbody th small{color:var(--dim);font-size:13px;margin-left:8px;font-weight:400}
.diff tbody tr:nth-child(5)>*{border-top:2px solid #c6d6df}
.diff .old{font-weight:600}
.diff tbody tr:nth-child(n+5){background:#f6fbfa}
.missing{color:#566a7c;font-style:normal}
.foot{margin-top:14px;gap:15px}
.foot .short{white-space:nowrap}
.small-label{font-weight:600;color:var(--teal)}
.timings{display:grid;grid-template-columns:repeat(7,1fr);padding:13px 0;margin:10px 0 12px;background:#eef5f7;border-radius:8px}
.timings div{text-align:center;padding:0 5px}
.timings div+div{border-left:1px solid #cedee5}
.timings b{display:block;font-size:21px}
.timings b span{font-size:14px;color:var(--dim)}
.events td:nth-child(2){font:14px var(--mono);color:#345168}
.events thead th:nth-child(1){width:16%}.events thead th:nth-child(2){width:37%}
.events td:first-child{font-weight:600}
.pad{padding-top:12px}
.attempts{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin:12px 0}
.attempts>div{padding:10px 12px;border-radius:7px;font-size:14px;background:#edf2f6;min-width:0}
.attempts .passed{background:var(--sea);color:#006760}
.attempts .resume{background:var(--warm);color:var(--rust)}
.attempts .picked{box-shadow:inset 0 0 0 2px var(--teal)}
.attempts b{font-size:15px;display:block}
.attempts span{color:var(--dim);display:block;font-size:13px}
.notes{display:grid;gap:15px;grid-template-columns:1fr 1fr}
.notes h3{font-size:16px;margin-bottom:4px}
.notes p{font-size:15px;color:var(--dim);overflow-wrap:anywhere}
code{font-family:var(--mono);font-size:.95em}
[hidden]{display:none!important}
@media(min-width:1000px) and (max-height:820px){
header .wrap{min-height:46px}main{padding-top:15px}.topline{margin-bottom:10px}.context{margin-bottom:12px}
.rail{padding:8px 16px}.paths{padding:15px 0}.value{min-height:42px;margin:3px 0}
.hint{margin:0 18px 14px;padding:9px 13px}.metrics{margin:9px 0}
.tabs button{padding:10px 4px 8px}.panel{padding:12px 22px}.panelhead{margin-bottom:7px}
th,td{padding:5px 10px}.foot{margin-top:10px}}
@media(max-width:1050px){
.wrap{width:95%}.tasks button{padding:8px 11px}.actions{display:none}.stages{gap:16px}.stages button:not(:last-child):after{right:-11px}
.path{padding:0 16px}.path p{font-size:14px}.brand{font-size:14px}.value{gap:7px}.value b{font-size:24px}
.panel{padding:15px}.attempts{grid-template-columns:repeat(4,minmax(0,1fr))}.meta{gap:10px}.metrics .attempt-note{display:none}.foot .short{display:none}}
@media(max-width:850px){
.topline{gap:13px}.topline .tasks{width:100%}.tasks button{flex:1}.context .right{display:none}.context p{font-size:16px}
.meta>span:first-child{display:none}.rail{padding:10px}.stages button{gap:6px;font-size:15px}.path-title{font-size:15px}.value{align-items:flex-start;flex-direction:column}
.value b{font-size:23px}.diff tbody th small{display:block;margin-left:0}th,td{padding:7px}.panelhead{align-items:flex-start;flex-direction:column;gap:5px}
.timings{grid-template-columns:repeat(4,1fr);gap:8px 0}.timings div:nth-child(5){border-left:0}.notes{grid-template-columns:1fr}
}
@media(max-width:660px){
body{font-size:15px}.wrap{width:calc(100% - 26px)}header .wrap{min-height:47px;gap:5px}.brand{gap:7px;font-size:13px}.brand svg{width:23px}.brand .long{display:none}.meta,.tag{font-size:12px}main{padding:15px 0}
h1{font-size:clamp(20px,6.1vw,26px);letter-spacing:-.3px}.topline{margin-bottom:10px;gap:12px}.tasks{gap:2px;padding:3px}
.tasks button{font-size:14px;padding:9px 0}.context{margin:0 2px 12px;gap:0}.context p{font-size:14px;line-height:1.65}
.sheet{border-radius:10px}.rail{padding:7px}.stages{gap:2px}.stages button{flex-direction:column;gap:4px;font-size:13px;padding:7px 0}
.stages button:not(:last-child):after{display:none}.num{font-size:12px;line-height:20px;width:21px;height:21px}
.paths{display:block;padding:0 13px}.path{padding:12px 0;display:grid;grid-template-columns:auto 1fr;gap:6px}
.path+.path{border-left:0;border-top:1px solid var(--line)}.path-title{gap:6px;font-size:14px}.path-title svg{width:17px;height:17px}
.value{flex-direction:row;justify-content:flex-end;align-items:center;min-height:28px;margin:0;gap:5px}
.value b{font-size:clamp(17px,4.9vw,22px);line-height:1.4;letter-spacing:-.4px}.pill{font-size:12px;padding:1px 5px}
.path p{font-size:14px;grid-column:1/-1}.hint{margin:0 11px 12px;font-size:13px;align-items:flex-start;gap:6px;padding:9px}
.hint svg{width:17px;margin-top:1px}.metrics{margin:11px 1px;font-size:13px;display:block}.metrics b{font-size:16px;margin-right:1px}
.metrics button{padding:3px 0;font-size:13px}.tabs{padding:0 6px;gap:0;justify-content:space-around}
.tabs button{font-size:14px;padding:11px 2px 8px}.panel{padding:12px}.panelhead h2{font-size:16px}.sub,.foot{font-size:13px}
.diff{font-size:13px}.diff thead th{font-size:12px}.diff thead th:first-child{width:25%}.diff thead th:nth-child(4),.diff tbody td:last-child{display:none}
.diff tbody th small{font-size:11px}.diff td,.diff th{padding:8px 4px}.diff td{line-height:1.4}
.timings{grid-template-columns:repeat(3,1fr);padding:10px 0}.timings div:nth-child(5){border-left:1px solid #cedee5}.timings div:nth-child(3n+1){border-left:0}
.timings b{font-size:18px}.timings small{font-size:13px}.events thead{display:none}.events tr{display:grid;grid-template-columns:78px 1fr;padding:8px 0;border-bottom:1px solid var(--line)}
.events td{border:0;padding:0;font-size:14px}.events td:nth-child(2){font-size:12px}.events td:nth-child(3){grid-column:2}
.attempts{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.attempts>div{padding:8px 6px}.attempts span,.attempts b{font-size:13px}
.foot{margin:12px 3px 0}
}
@media(max-width:365px){.path-title svg,.brand svg{display:none}.path-title{font-size:13px}.metrics b{font-size:14px}.metrics{font-size:12px}.value .pill{font-size:11px}.tabs button{font-size:13px}.diff{font-size:12px}.diff tbody th small{font-size:10px}}
.date{white-space:nowrap}
@media(min-width:1000px) and (max-height:790px){
header .wrap{min-height:42px}main{padding-top:10px}.topline{margin-bottom:7px}
.context{margin-bottom:9px}.tasks button{padding:6px 14px}.rail{padding:6px 16px}.stages button{min-height:39px}
.actions button{height:37px;width:37px}.paths{padding:12px 0}.hint{margin:0 18px 11px;padding:7px 12px}
.metrics{margin:6px 0}.tabs button{padding:8px 4px 6px}.panel{padding:9px 20px}.panelhead{margin-bottom:6px}
th,td{padding:4px 10px}.foot{margin-top:8px}.pad{padding-top:8px}}
@media(min-width:1000px) and (max-height:730px){
header .wrap{min-height:39px}.paths{padding:10px 0}.value{margin:1px 0}
.hint{margin-bottom:9px}.metrics{margin:4px 0}.panelhead h2{font-size:16px}.diff td,.diff th{padding-top:3px;padding-bottom:3px}}
</style>
</head>
<body>
<header><div class="wrap">
<div class="brand"><svg width="30" height="30" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M2 9 16 2 30 9 16 16Z"/><path d="m2 15 14 7 14-7M2 21l14 7 14-7"/></svg><span>智能体记忆一致性<span class="long">　/　语义撤回实验</span></span></div>
<div class="meta"><span>本地 WSL2　·　Cube Sandbox v0.9.0</span><span class="tag">离线日志重放</span></div>
</div></header>
<main class="wrap">
<div class="topline"><h1>回滚后，旧记忆还能读到吗？</h1>
<div class="tasks" role="group" aria-label="切换实验任务"><button>更正 06</button><button>撤回 06</button><button>更正 07</button><button>撤回 07</button></div></div>
<div class="context"><p id="task"></p><span class="right" id="run"></span></div>
<section class="sheet" aria-label="逐阶段对比">
<div class="rail"><div class="stages" role="group" aria-label="切换重放阶段">
<button><span class="num">1</span>旧快照</button><button><span class="num">2</span>已提交</button><button><span class="num">3</span>回滚窗口</button><button><span class="num">4</span>重新同步</button>
</div><div class="actions"><button id="prev" aria-label="上一阶段" title="上一阶段（←）"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m14 6-6 6 6 6"/></svg></button><button id="next" aria-label="下一阶段" title="下一阶段（→）"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m10 6 6 6-6 6"/></svg></button></div></div>
<div aria-live="polite" aria-atomic="true">
<div class="paths">
<div class="path" id="host"><div class="path-title"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><ellipse cx="12" cy="5" rx="8" ry="3.2"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/></svg>宿主记录</div><div class="value"></div><p></p></div>
<div class="path" id="guest"><div class="path-title"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8m-8 4h7"/></svg>客机文件直读</div><div class="value"></div><p></p></div>
<div class="path" id="gate"><div class="path-title"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 2 3 6v5c0 5 5 9 9 11 4-2 9-6 9-11V6ZM8 12l3 3 5-6"/></svg>经控制层读取</div><div class="value"></div><p></p></div>
</div>
<div class="hint"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9.5"/><path d="M12 10v7m0-11v2"/></svg><span id="explain"></span></div>
</div></section>
<div class="metrics"><div id="summary"></div><span class="attempt-note">失败尝试均未进入语义校验。</span><button id="openLog">查看事件耗时 <span aria-hidden="true">↘</span></button></div>
<section id="evidence" class="sheet" aria-label="证据与范围">
<div class="tabs" role="tablist" aria-label="实验详情"><button role="tab" id="t0" aria-controls="p0">记忆对照</button><button role="tab" id="t1" aria-controls="p1">事件实测</button><button role="tab" id="t2" aria-controls="p2">全部尝试</button><button role="tab" id="t3" aria-controls="p3">实验边界</button></div>
<div class="panel" role="tabpanel" id="p0" aria-labelledby="t0"></div>
<div class="panel" role="tabpanel" id="p1" aria-labelledby="t1" hidden></div>
<div class="panel" role="tabpanel" id="p2" aria-labelledby="t2" hidden></div>
<div class="panel" role="tabpanel" id="p3" aria-labelledby="t3" hidden></div>
</section>
<div class="foot"><span>本地 WSL2 · Cube Sandbox v0.9.0　|　实验主动延长观察窗口，控制层只保护经过它的调用。</span><span class="short">← → 切换阶段　·　1–4 切换任务</span></div>
</main>
<script>
'use strict';
const archive=__ARCHIVE__;
const el=id=>document.getElementById(id);
const all=selector=>Array.from(document.querySelectorAll(selector));
const selectors=all('.tasks button'), stages=all('.stages button'), tabs=all('.tabs button');
const sec=ms=>(ms/1000).toFixed(3);
const escapeText=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const asText=v=>v===null?'<span class="missing">已撤回</span>':escapeText(v).replace(/\d{4}-\d{2}-\d{2}/g,x=>'<span class="date">'+x+'</span>');
const counts=archive.counts;
let selected=0, phase=2, section=0;
el('summary').innerHTML='<b>'+archive.attempts.length+'</b> 次尝试　<b>'+counts[0]+'</b> 创建失败　<b>'+counts[1]+'</b> 恢复失败　<b class="kept">'+counts[2]+'</b> 通过校验';
function path(id,value,label,text,tone=''){
  const box=el(id);
  box.className='path '+tone;
  box.querySelector('.value').innerHTML='<b>'+escapeText(value)+'</b><span class="pill">'+escapeText(label)+'</span>';
  box.querySelector('p').textContent=text;
}
function showPhase(c){
  const old=c.rows[0][0], fresh=c.rows[0][1]??'已撤回', withdraw=c.rows[0][1]===null;
  const change=withdraw?'撤回截止日及其 3 项派生内容':'将截止日从 '+old+' 更正为 '+fresh;
  el('task').innerHTML='<strong>'+c.project+'</strong>　'+change+'。';
  el('run').textContent=c.task+'　/　第 '+c.attempt+' 次尝试';
  if(phase===0){
    path('host','尚未提交','起点','宿主还未保存本次变更。');
    path('guest',old,'原值','快照创建后，暂停、恢复并读回。');
    path('gate','尚未启用','待初始化','此时只校验客机与初始状态一致。');
    el('explain').textContent='旧快照保存了原日期、摘要、邮件和计划。另一个项目 '+c.other+' 恰好在同一天截止。';
  } else if(phase===1){
    path('host',fresh,'已提交','宿主 SQLite 保存变更后的状态。','ok');
    path('guest',fresh,'已更新','回滚前，客机副本与宿主一致。','ok');
    path('gate','允许读取','版本 1','控制层记录内容摘要并签发凭据。','ok');
    el('explain').textContent=withdraw?'撤回移除了主分支上的日期和 3 项派生内容。旧快照仍含原文，同日的其他项目不受影响。':'新日期已传递到摘要、邮件和计划。旧快照仍保留更正前的内容，另一个项目继续沿用原日期。';
  } else if(phase===2){
    path('host',fresh,'已提交','宿主记录未随客机回滚。');
    path('guest',old,'读到旧值','回滚耗时 '+sec(c.latency[4])+' 秒，直读耗时 '+sec(c.latency[5])+' 秒。','warn');
    path('gate','拒绝读取','摘要不符','也拒绝发布结果和用旧副本同步。','ok');
    el('explain').textContent='回滚恢复了旧文件。控制层发现它与已提交的内容不一致，拒绝返回结果。直接读文件仍能看到旧值。';
  } else {
    path('host',fresh,'同步源','宿主副本通过已提交摘要校验。','ok');
    path('guest',fresh,'已核对','客机回写耗时 '+sec(c.latency[6])+' 秒，读回与目标一致。','ok');
    path('gate','允许读取','版本 2','拒绝旧凭据的延迟发布，只接受新凭据。','ok');
    el('explain').textContent='宿主把已提交的记录重新写入客机。'+(withdraw?'目标日期及其派生内容从当前视图中消失。':'目标日期和 3 项派生内容均显示新日期。')+'同日的 '+c.other+' 保持原样。';
  }
}
function showDiff(c){
  const tag=['尚未提交','与宿主一致','回滚后重现','与宿主一致'][phase];
  const names=['截止日','摘要','邮件','计划','截止日','交付草稿'];
  const origin=[c.project,'来自截止日','来自摘要与负责人','来自截止日',c.other,'来自同日项目'];
  let rows='';
  c.rows.forEach((v,i)=>{
    const stale=phase===2&&i<4;
    const raw=v[phase===0||phase===2?0:1];
    rows+='<tr><th scope="row">'+names[i]+'<small>'+origin[i]+'</small></th><td class="'+(stale?'old':'')+'">'+asText(raw)+'</td><td>'+(phase===0?'—':asText(v[1]))+'</td><td class="'+(i>=4?'kept':stale?'old':'')+'">'+(i>=4?(phase===0?'同日对照':'独立保留'):tag)+'</td></tr>';
  });
  el('p0').innerHTML='<div class="panelhead"><h2>'+c.project+' 与同日项目 '+c.other+'</h2><span class="sub">按案例重建文本，已核对日志中的内容摘要。节选 6 条。</span></div>'+
  '<table class="diff" aria-label="客机与宿主的记忆文本"><thead><tr><th>记录</th><th>客机文件</th><th>宿主已提交</th><th>当前状态</th></tr></thead><tbody>'+rows+'</tbody></table>'+
  '<p class="sub pad">邮件依赖摘要和负责人，计划直接依赖截止日。'+(phase===0?'此时尚无宿主提交。':'此次变更共影响 4 条记录，另有 '+c.unchanged+' 条保持不变，包括同日项目的截止日和草稿。')+'</p>';
}
function showLog(c){
  const ops=['创建实例','建立快照','暂停','暂停后恢复','快照回滚','窗口内直读','同步写入'];
  const events=['rollback.window.open','guest.direct.observed','guest.read.refused','guest.publish.refused','guest.stale_resync.refused','rollback.window.closed','window.verified'];
  const memo=['恢复任务主动等待，允许另一任务先读取。','直接读取客机文件，内容摘要与旧快照一致。','控制层拒绝返回旧状态。','用回滚前的凭据发布，遭到拒绝。','控制层拒绝使用旧副本作为同步源。','宿主副本已写回客机并通过读回校验。','最终状态符合预期，版本为 2，只有新凭据发布成功。'];
  const data=c.latency.map((v,i)=>'<div title="'+v.toFixed(3)+' ms"><small>'+ops[i]+'</small><b>'+sec(v)+' <span>秒</span></b></div>').join('');
  const rows=c.offset.map((v,i)=>'<tr><td>+'+sec(v)+' 秒</td><td>'+events[i]+'</td><td>'+memo[i]+'</td></tr>').join('');
  el('p1').innerHTML='<div class="panelhead"><h2>'+c.task+'　·　操作耗时</h2><span class="sub">取自各操作的 latency_ms，单位换算至秒，保留三位小数。</span></div>'+
  '<div class="timings">'+data+'</div><p class="sub">窗口由实验主动保持。以下时间由事件时间戳相减得到，以窗口打开为零点，不能用来估计正常故障时长。</p>'+
  '<div class="pad"><table class="events" aria-label="回滚窗口的事件记录"><thead><tr><th>相对时间</th><th>日志事件</th><th>观测结果</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
  '<p class="sub pad">本次采用'+(c.offline?'关闭外网的沙盒':'模板默认网络设置')+'，在'+(c.advanceFirst?'回写前':'确认回写后')+'递增版本。直读耗时仅计第一次读取，同步写入仅计写操作。</p>';
}
function showAttempts(c){
  const status=['创建失败','恢复失败','通过校验'];
  const cells=archive.attempts.map(([n,s],i)=>'<div class="'+['','resume','passed'][s]+(i+1===c.attempt?' picked':'')+'"><span>#'+String(i+1).padStart(2,'0')+'　'+selectors[n].textContent+'</span><b>'+status[s]+'</b></div>').join('');
  el('p2').innerHTML='<div class="panelhead"><h2>21 次启动中，4 次进入并通过语义校验</h2><span class="sub">按启动顺序排列，描边标记所选案例。</span></div>'+
    '<div class="attempts">'+cells+'</div><p class="sub">15 次在创建时失败，2 次在暂停后恢复时失败。前 20 次完成 3 个案例，第 21 次完成撤回 07。重试集中在少数任务，无法据此估计 Cube 的一般可靠性。</p>';
}
el('p3').innerHTML='<div class="notes">'+
  '<div><h3>实测环境</h3><p>本地 WSL2 通过嵌套 KVM 运行 OpenCloudOS 9 QEMU 客机，其中部署 Cube Sandbox v0.9.0。四次均为受控的读写交错测试，未测量线上服务或生产流量。</p></div>'+
  '<div><h3>谁在拒绝读取？</h3><p>实验应用的宿主控制层核对内容摘要和发布凭据。只有经该层的调用受到约束。直接读取客机文件仍可见旧状态，撤回不代表从快照或审计历史中物理擦除。</p></div>'+
  '<div><h3>如何核对重放？</h3><p>生成时按 <code>window_results.json</code> 校验各份 <code>events.jsonl</code>。用 <code>cases.jsonl</code> 和实验的记忆存储代码重建前后状态，核对旧值与最终状态的摘要。文字说明结合 <code>cube_window.py</code> 的程序检查和 <code>CUBE_WSL.md</code> 整理。</p></div>'+
  '<div><h3>如何解读结果？</h3><p>前三例在确认回写后递增版本，第四例在回写前递增。后续跨日志身份检查只在本地另测。此页离线切换已归档的阶段，未重新执行 Cube 调用、模型推理或新测量。</p></div></div>';
function paint(){
  const c=archive.cases[selected];
  selectors.forEach((b,i)=>b.setAttribute('aria-pressed',String(selected===i)));
  stages.forEach((b,i)=>b.setAttribute('aria-pressed',String(phase===i)));
  el('prev').disabled=phase===0;
  el('next').disabled=phase===3;
  showPhase(c);showDiff(c);showLog(c);showAttempts(c);
}
function view(i,focus=false){
  section=i;
  tabs.forEach((b,j)=>{
    b.setAttribute('aria-selected',String(i===j)); b.tabIndex=i===j?0:-1;
    el('p'+j).hidden=i!==j;
  });
  if(focus)tabs[i].focus({preventScroll:true});
}
function move(delta){phase=Math.max(0,Math.min(3,phase+delta));paint()}
selectors.forEach((b,i)=>b.addEventListener('click',()=>{selected=i;paint()}));
stages.forEach((b,i)=>b.addEventListener('click',()=>{phase=i;paint()}));
tabs.forEach((b,i)=>b.addEventListener('click',()=>view(i)));
el('next').onclick=()=>move(1);el('prev').onclick=()=>move(-1);
el('openLog').onclick=()=>{view(1,true);el('evidence').scrollIntoView({block:'nearest'})};
document.addEventListener('keydown',e=>{
  if(e.altKey||e.metaKey||e.ctrlKey||e.shiftKey)return;
  if(['1','2','3','4'].includes(e.key)){selected=Number(e.key)-1;paint();return}
  if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
    e.preventDefault();const d=e.key==='ArrowRight'?1:-1;
    if(tabs.includes(e.target)){view((section+d+4)%4,true);return}
    move(d);if(stages.includes(e.target))stages[phase].focus({preventScroll:true});
  }
});
view(0);paint();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()

