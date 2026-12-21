"""Single-event-loop publication gate for non-transactional multi-record edits."""
import asyncio
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


class IncompleteEdit(RuntimeError):
    pass


def fingerprint(records):
    return hashlib.sha256(json.dumps(records,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


class PublicationGate:
    """One coordinator per scope. Every participating reader/writer must use it.

    The durable intent allows a replacement coordinator to finish an interrupted
    update against a surviving backend. Only updates/deletions are accepted.
    """
    def __init__(self, backend, journal, scope):
        self._lock = asyncio.Lock()
        self._backend, self._path, self.scope = backend, Path(journal).resolve(), scope
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS edits (scope TEXT PRIMARY KEY, rev INTEGER, "
                       "committed TEXT, intent TEXT, instance TEXT NOT NULL)")
            # Upgrade old journals in place, including interrupted intents. A
            # newly created scope must not accept a prior incarnation's handles.
            if "instance" not in {c[1] for c in db.execute("PRAGMA table_info(edits)")}:
                db.execute("ALTER TABLE edits ADD COLUMN instance TEXT")
            db.execute("UPDATE edits SET instance=lower(hex(randomblob(16))) WHERE instance IS NULL")
            row=db.execute("SELECT instance FROM edits WHERE scope=?",(scope,)).fetchone()
            self._instance=row[0] if row else None

    def _state(self):
        with closing(sqlite3.connect(self._path)) as db:
            row=db.execute("SELECT rev,committed,intent FROM edits WHERE scope=? AND instance=?",
                           (self.scope,self._instance)).fetchone()
        if not row:
            raise IncompleteEdit("Uninitialized or missing journal")
        return row

    async def initialize(self):
        async with self._lock:
            state=await self._backend.read()
            instance=uuid4().hex
            with closing(sqlite3.connect(self._path)) as db, db:
                db.execute("INSERT INTO edits(scope,rev,committed,intent,instance) VALUES(?,1,?,NULL,?)",
                           (self.scope,fingerprint(state),instance))
            self._instance=instance

    async def capture(self):
        async with self._lock:
            rev,expected,pending=self._state()
            if pending is not None:
                raise IncompleteEdit("Finish the interrupted edit before reading")
            state=await self._backend.read()
            if fingerprint(state)!=expected:
                raise IncompleteEdit("Backend differs from the committed revision")
            if self._state()!=(rev,expected,None):
                raise IncompleteEdit("Journal changed during capture")
            return (self.scope,rev,expected,self._instance),state

    async def publish(self, token, publish):
        """The callback must publish its in-process result synchronously."""
        async with self._lock:
            rev,expected,pending=self._state()
            if pending is not None or token!=(self.scope,rev,expected,self._instance):
                return False
            if fingerprint(await self._backend.read())!=expected:
                raise IncompleteEdit("Uncoordinated backend write")
            if self._state()!=(rev,expected,None):
                return False
            publish()
            return True

    async def change(self, token, changes):
        async with self._lock:
            rev,expected,pending=self._state()
            if pending is not None:
                raise IncompleteEdit("Pending edit")
            if token!=(self.scope,rev,expected,self._instance):
                raise ValueError("Stale edit")
            state=await self._backend.read()
            if fingerprint(state)!=expected:
                raise IncompleteEdit("Uncoordinated backend write")
            if self._state()!=(rev,expected,None):
                raise IncompleteEdit("Journal changed during edit")
            if any(k not in state or (v is not None and not isinstance(v,str)) for k,v in changes.items()):
                raise ValueError("Only existing string records can be updated or withdrawn")
            delta={k:v for k,v in changes.items() if v!=state[k]}
            if not delta:
                return 0
            after={k:delta.get(k,v) for k,v in state.items() if delta.get(k,v) is not None}
            # Retain fingerprints of superseded rows, not a second copy of the old text.
            payload=json.dumps(dict(prior={k:fingerprint(state[k]) for k in delta},
                                    delta=delta, final=fingerprint(after)))
            with closing(sqlite3.connect(self._path)) as db, db:
                cur=db.execute("UPDATE edits SET intent=? WHERE scope=? AND rev=? AND instance=? AND intent IS NULL",
                               (payload,self.scope,rev,self._instance))
                if cur.rowcount!=1:
                    raise IncompleteEdit("Conflicting edit")
            return await self._finish(rev,payload)

    async def recover(self):
        async with self._lock:
            rev,_,payload=self._state()
            return 0 if payload is None else await self._finish(rev,payload)

    async def resync(self, authoritative):
        """Restore a rolled-back replica from a host copy matching the committed digest."""
        async with self._lock:
            rev,expected,pending=self._state()
            if pending is not None or fingerprint(authoritative)!=expected:
                raise IncompleteEdit("Authoritative copy is not the committed state")
            # Fence late publishers before restoring the bytes. If the write raises
            # after taking effect, a new coordinator still rejects pre-restore tokens.
            with closing(sqlite3.connect(self._path)) as db, db:
                cur=db.execute("UPDATE edits SET rev=rev+1 WHERE scope=? AND rev=? AND instance=? AND intent IS NULL",
                               (self.scope,rev,self._instance))
                if cur.rowcount!=1:
                    raise IncompleteEdit("Revision changed during resynchronization")
            await self._backend.replace_all(json.loads(json.dumps(authoritative)))
            if fingerprint(await self._backend.read())!=expected:
                raise IncompleteEdit("Resynchronization failed")
            if self._state()!=(rev+1,expected,None):
                raise IncompleteEdit("Journal changed during resynchronization")

    async def _finish(self, rev, payload):
        intent=json.loads(payload)
        def still_current():
            current_rev,_,current_intent=self._state()
            if (current_rev,current_intent)!=(rev,payload):
                raise IncompleteEdit("Pending edit was replaced")
        still_current()
        current=await self._backend.read()
        still_current()
        writes={}
        projected=current.copy()
        for k,v in intent["delta"].items():
            if current.get(k)==v:
                continue
            if k not in current or fingerprint(current[k])!=intent["prior"][k]:
                raise IncompleteEdit("Edited record diverged")
            writes[k]=v
            if v is None:
                projected.pop(k)
            else:
                projected[k]=v
        if fingerprint(projected)!=intent["final"]:
            raise IncompleteEdit("Independent record diverged")
        for k,v in writes.items():
            await self._backend.put(k,v)
            still_current()
        if fingerprint(await self._backend.read())!=intent["final"]:
            raise IncompleteEdit("Partial write")
        with closing(sqlite3.connect(self._path)) as db, db:
            cur=db.execute("UPDATE edits SET rev=rev+1,committed=?,intent=NULL "
                           "WHERE scope=? AND rev=? AND instance=? AND intent=?",
                           (intent["final"],self.scope,rev,self._instance,payload))
            if cur.rowcount!=1:
                raise IncompleteEdit("Journal revision changed")
        return len(writes)
