"""Deterministic SQLite and asyncio cases. The backend is a local test double."""
import argparse
import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile


HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
CASES = []
BASE = {"date": "10", "summary": "Due 10", "owner": "Mina"}
DELTA = {"date": None, "summary": None}
FINAL = {"owner": "Mina"}


def case(group):
    def register(fn):
        CASES.append((group, fn))
        return fn
    return register


def check(ok, msg):
    if not ok:
        raise AssertionError(msg)


async def raises(exc, operation):
    try:
        await operation
    except exc:
        return
    raise AssertionError("Expected " + exc.__name__)


async def denied(operation):
    try:
        result = await operation
    except (IncompleteEdit, ValueError):
        return
    check(result is False, "Unexpectedly accepted an obsolete operation")


class Backend:
    def __init__(self):
        self.state = BASE.copy()
        self.puts = []
        self.fail_at = None
        self.pause_read = False
        self.waiting = asyncio.Event()
        self.resume = asyncio.Event()

    async def read(self):
        snapshot = self.state.copy()
        if self.pause_read:
            self.pause_read = False
            self.waiting.set()
            await self.resume.wait()
        return snapshot

    async def put(self, key, value):
        self.puts.append(key)
        if value is None:
            del self.state[key]
        else:
            self.state[key] = value
        if self.fail_at == len(self.puts):
            raise OSError("ack lost after put")

    async def replace_all(self, values):
        self.state = values.copy()
        if self.fail_at == "resync":
            raise OSError("ack lost after replacement")


class Test:
    def __init__(self, folder):
        self.path = folder / "journal.sqlite"
        self.backend = Backend()
        self.gate = self.open()
        self.sent = []

    def open(self, path=None):
        return PublicationGate(self.backend, path or self.path, "project")

    async def start(self):
        await self.gate.initialize()
        self.token, state = await self.gate.capture()
        check(state == BASE, "Initial backend snapshot changed")

    async def replace(self):
        self.path.rename(self.path.with_name("retired.sqlite"))
        new = self.open()
        await new.initialize()
        return self.open()

    def emit(self):
        self.sent.append(True)

    async def fresh(self, gate, state):
        token, actual = await gate.capture()
        check(actual == state, "Incorrect visible state")
        check(not self.sent, "Obsolete callback executed")
        check(await gate.publish(token, self.emit) and self.sent == [True], "Fresh result failed")


@case("identity")
async def cross_journal_publish(t):
    other = t.open(t.path.with_name("other.sqlite"))
    await other.initialize()
    await denied(other.publish(t.token, t.emit))
    await t.fresh(other, BASE)


@case("identity")
async def cross_journal_change(t):
    other = t.open(t.path.with_name("other.sqlite"))
    await other.initialize()
    await denied(other.change(t.token, DELTA))
    check(not t.backend.puts, "Foreign token wrote the backend")
    await t.fresh(other, BASE)


@case("identity")
async def restart_preserves_valid_token(t):
    reopened = t.open()
    check((await reopened.capture())[0] == t.token, "Restart changed a current handle")
    check(await reopened.publish(t.token, t.emit) and t.sent == [True], "Valid token failed")


@case("identity")
async def same_path_recreated_and_reopened(t):
    reopened = await t.replace()
    await denied(reopened.publish(t.token, t.emit))
    await denied(reopened.change(t.token, DELTA))
    await t.fresh(reopened, BASE)


@case("identity")
async def retired_coordinator_change(t):
    reopened = await t.replace()
    await denied(t.gate.change(t.token, DELTA))
    check(not t.backend.puts, "Retired gate wrote the new backend")
    await t.fresh(reopened, BASE)


async def replace_during_read(t, operation):
    t.backend.pause_read = True
    task = asyncio.create_task(operation)
    try:
        await asyncio.wait_for(t.backend.waiting.wait(), 3)
        reopened = await t.replace()
    finally:
        t.backend.resume.set()
    await denied(task)
    return reopened


@case("replacement")
async def replace_while_publishing(t):
    reopened = await replace_during_read(t, t.gate.publish(t.token, t.emit))
    await t.fresh(reopened, BASE)


@case("replacement")
async def replace_while_capturing(t):
    reopened = await replace_during_read(t, t.gate.capture())
    await t.fresh(reopened, BASE)


@case("replacement")
async def replace_while_changing(t):
    reopened = await replace_during_read(t, t.gate.change(t.token, DELTA))
    check(not t.backend.puts, "Retired editor wrote after the journal changed")
    await t.fresh(reopened, BASE)


@case("replacement")
async def replace_while_resyncing(t):
    t.backend.state = FINAL.copy()
    reopened = await replace_during_read(t, t.gate.resync(BASE))
    await t.fresh(reopened, BASE)


@case("replacement")
async def replace_while_recovering(t):
    t.backend.fail_at = 1
    await raises(OSError, t.gate.change(t.token, DELTA))
    remaining = t.backend.state.copy()
    reopened = await replace_during_read(t, t.open().recover())
    check(t.backend.puts == ["date"], "Retired recovery issued writes after replacement")
    await t.fresh(reopened, remaining)


@case("migration")
async def legacy_journal(t):
    # Build a genuine four-column schema with two scopes. The second scope
    # lost the first deletion's acknowledgment just before the upgrade.
    path = t.path.with_name("legacy.sqlite")
    committed = fingerprint(BASE)
    intent = json.dumps(dict(prior={k: fingerprint(BASE[k]) for k in DELTA},
                             delta=DELTA, final=fingerprint(FINAL)))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE edits(scope TEXT PRIMARY KEY, rev INTEGER, committed TEXT, intent TEXT)")
        db.executemany("INSERT INTO edits VALUES (?,?,?,?)",
                       [("project", 7, committed, None), ("pending", 4, committed, intent)])
    clean = t.open(path)
    current, state = await clean.capture()
    check(state == BASE and current[1] == 7, "Legacy committed state changed")
    await denied(clean.publish(("project", 7, committed), t.emit))
    check((await t.open(path).capture())[0] == current, "Repeated migration changed identity")
    await t.fresh(clean, BASE)
    other = Backend()
    del other.state["date"]
    pending = PublicationGate(other, path, "pending")
    await raises(IncompleteEdit, pending.capture())
    check(await pending.recover() == 1 and other.puts == ["summary"], "Lost or replayed legacy intent")
    reopened = PublicationGate(other, path, "pending")
    token, state = await reopened.capture()
    check(token[1] == 5 and state == FINAL and await reopened.recover() == 0, "Migration lost final commit")


@case("delayed")
async def late_after_withdrawal(t):
    check(await t.gate.change(t.token, DELTA) == 2, "Withdrawal failed")
    await denied(t.gate.publish(t.token, t.emit))
    await t.fresh(t.gate, FINAL)


@case("delayed")
async def late_after_round_trip(t):
    await t.gate.change(t.token, {"owner": "Aiko"})
    changed, _ = await t.gate.capture()
    await t.gate.change(changed, {"owner": BASE["owner"]})
    await denied(t.gate.publish(t.token, t.emit))
    await t.fresh(t.gate, BASE)


@case("delayed")
async def no_op_preserves_reader(t):
    check(await t.gate.change(t.token, {"date": "10"}) == 0 and not t.backend.puts, "No-op wrote")
    check(await t.gate.publish(t.token, t.emit) and t.sent == [True], "No-op invalidated handle")


async def lost_ack(t, index):
    t.backend.fail_at = index
    await raises(OSError, t.gate.change(t.token, DELTA))
    gate = t.open()
    await raises(IncompleteEdit, gate.capture())
    await denied(gate.publish(t.token, t.emit))
    check(await gate.recover() == 2 - index, "Recovery wrote the wrong number of records")
    check(await t.open().recover() == 0, "Second recovery repeated writes")
    check(t.backend.puts == list(DELTA), "Missing or duplicate backend write")
    check((await gate.capture())[0][1] == t.token[1]+1, "Recovery committed the wrong revision")
    await denied(gate.publish(t.token, t.emit))
    await t.fresh(gate, FINAL)


@case("recovery")
async def lost_ack_first(t):
    await lost_ack(t, 1)


@case("recovery")
async def lost_ack_last(t):
    await lost_ack(t, 2)


@case("recovery")
async def unrelated_drift_blocks_recovery(t):
    t.backend.fail_at = 1
    await raises(OSError, t.gate.change(t.token, DELTA))
    t.backend.state["owner"] = "Aiko"
    await raises(IncompleteEdit, t.open().recover())
    check(t.backend.puts == ["date"] and t.backend.state["owner"] == "Aiko", "External change overwritten")
    await raises(IncompleteEdit, t.open().capture())


async def rollback(t, lost):
    await t.gate.change(t.token, DELTA)
    token, good = await t.gate.capture()
    t.backend.state = BASE.copy()
    await raises(IncompleteEdit, t.gate.capture())
    await denied(t.gate.publish(token, t.emit))
    await raises(IncompleteEdit, t.gate.resync(BASE))
    if lost:
        t.backend.fail_at = "resync"
        await raises(OSError, t.gate.resync(good))
    else:
        await t.gate.resync(good)
    gate = t.open()
    await denied(gate.publish(token, t.emit))
    await denied(gate.publish(t.token, t.emit))
    check((await gate.capture())[0][1] == token[1]+1, "Resync did not advance exactly once")
    await t.fresh(gate, FINAL)


@case("rollback")
async def rollback_and_resync(t):
    await rollback(t, False)


@case("rollback")
async def rollback_with_lost_resync_ack(t):
    await rollback(t, True)


async def execute(source):
    global PublicationGate, IncompleteEdit, fingerprint
    sys.path.insert(0, str(source))
    from publication import PublicationGate, IncompleteEdit, fingerprint
    digest = hashlib.sha256(Path(sys.modules["publication"].__file__).read_bytes()).hexdigest()
    rows = []
    for group, fn in CASES:
        row = dict(group=group, case=fn.__name__, passed=False)
        try:
            with tempfile.TemporaryDirectory() as folder:
                t = Test(Path(folder))
                await t.start()
                await asyncio.wait_for(fn(t), 10)
                row["passed"] = True
        except Exception as exc:
            row.update(error=type(exc).__name__, detail=str(exc))
        rows.append(row)
    return dict(source_sha256={"publication": digest}, tests=len(rows),
                passed=sum(row["passed"] for row in rows), results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=SRC)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = asyncio.run(execute(args.source.resolve(strict=True)))
    if args.output:
        with args.output.open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2)
    if args.verify:
        check(json.loads(args.verify.read_text(encoding="utf8")) == report, "Audit results changed")
    print(report["passed"], "/", report["tests"])
    for row in report["results"]:
        if not row["passed"]:
            print(row["case"], row["error"], row["detail"])
    if report["passed"] != report["tests"]:
        raise SystemExit(1)
