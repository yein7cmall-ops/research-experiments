"""Versioned, in-memory research runtime. No external side effects or persistent secrets."""
from dataclasses import dataclass, field
from threading import RLock
from collections import Counter
from typing import Callable

@dataclass(frozen=True, slots=True)
class Frame:
    name: str
    text: str | None
    proof: tuple[tuple[str,int],...]

@dataclass(frozen=True, slots=True)
class Basis:
    scope: tuple
    status: str
    choice: Frame | None

@dataclass(frozen=True, slots=True)
class Decision:
    action: str
    targets: tuple[str,...]=()
    def __post_init__(self):
        if self.action not in ('WRITE','CANCEL','DEFER','ASK','STOP','HOLD'):
            raise ValueError('unknown action')
        if type(self.targets)!=tuple or (self.action=='WRITE')!=bool(self.targets):
            raise ValueError('only a write needs targets')
        if len(set(self.targets))!=len(self.targets) or any(x not in GRID for x in self.targets):
            raise ValueError('invalid target')
    def value(self):return [self.action,list(self.targets)]

GRID=frozenset(s+'.'+t for s in 'GHJK' for t in 'XYZ')

@dataclass(frozen=True,slots=True,eq=False)
class Build:
    name: str
    revision: int
    parents: tuple[Frame,...]

class Ledger:
    """Single authoritative store. An exact closure is pinned whenever an artifact is built."""
    def __init__(self):
        self.lock=RLock()
        self._clock={}
        self._active={}
        self.epoch=0
        self._callbacks=[]
        self._spent=set()
        self._builds=set()
    def start_build(self,name,parents):
        """Capture the exact source frames for a delayed derivation."""
        if type(name) is not str or not name or type(parents) not in (tuple,list):
            raise ValueError('a derived target and parents are required')
        parents=tuple(parents)
        if not parents or any(type(p) is not str or not p for p in parents) or len(set(parents))!=len(parents):
            raise ValueError('provide all unique source IDs')
        with self.lock:
            frames=self.view(parents)
            if any(f.text is None or name in dict(f.proof) for f in frames):
                raise ValueError('invalid derivation')
            task=Build(name,self._clock.get(name,0),frames)
            self._builds.add(task)
            return task
    def cancel_build(self,task):
        with self.lock:self._builds.discard(task)
    def publish(self,task,text):
        """An in-flight artifact cannot be rebound to a newer source or overwrite a revised target."""
        if not isinstance(task,Build) or type(text) is not str:return False
        with self.lock:
            if task not in self._builds:return False
            self._builds.remove(task)
            if task.revision!=self._clock.get(task.name,0) or not all(self.valid(f) for f in task.parents):return False
            self.apply([dict(op='put',id=task.name,text=text,deps=[f.name for f in task.parents])])
            return True
    def apply(self,events):
        """Validate the whole batch before publishing. Invalid descendants leave the active store."""
        # Materialize external iterators before taking a snapshot. apply is for trusted,
        # synchronous events. Delayed artifacts must go through start_build/publish.
        batch=[]
        for e in events:
            if type(e) is not dict:raise ValueError("plain event dicts required")
            r=dict(e)
            if 'deps' in r:
                if type(r['deps']) is not list or any(type(k) is not str for k in r['deps']):raise ValueError('bad deps')
                r['deps']=r['deps'].copy()
            batch.append(r)
        with self.lock:
            clocks=self._clock.copy();live=self._active.copy();changed=set();n=0
            for e in batch:
                if not isinstance(e,dict) or e.get('op') not in ('put','revoke'):
                    raise ValueError('bad operation')
                key=e.get('id')
                if type(key) is not str or not key:raise ValueError('missing id')
                deps={}
                if e['op']=='put':
                    if set(e)!={'op','id','text','deps'} or type(e['text']) is not str or not isinstance(e['deps'],list):
                        raise ValueError('put needs explicit provenance')
                    if len(set(e['deps']))!=len(e['deps']):raise ValueError('duplicate dependency')
                    for parent in e['deps']:
                        if parent not in live:raise ValueError('cannot derive from an invalid record')
                        deps.update(live[parent].proof)
                    if key in deps:raise ValueError('cycle')
                elif set(e)!={'op','id'}:raise ValueError('invalid revocation')
                clocks[key]=clocks.get(key,0)+1
                changed.add(key);n+=1
                for name,f in list(live.items()):
                    if any(x==key for x,_ in f.proof):
                        del live[name];changed.add(name)
                if e['op']=='put':
                    deps[key]=clocks[key]
                    live[key]=Frame(key,e['text'],tuple(sorted(deps.items())))
            if n:
                self._clock,self._active=clocks,live
                self.epoch+=n
                self._builds={task for task in self._builds if task.name not in changed and not any(
                    key in changed for f in task.parents for key,_ in f.proof)}
                for cb in self._callbacks:cb(changed)
    def view(self,ordered):
        with self.lock:
            return tuple(self._active.get(k,Frame(k,None,((k,self._clock.get(k,0)),))) for k in ordered)
    def valid(self,frame):
        with self.lock:return frame.text is not None and self._active.get(frame.name)==frame

def first_unsafe(old,new):
    """Frame index of first unverified dependency, including same-text replacements."""
    for j,(a,b) in enumerate(zip(old,new)):
        if a!=b or a.text is None:return j
    return min(len(old),len(new))

def prefix_limit(old_ids,new_ids,field_start_old,field_start_new,old_frames,new_frames,block=1):
    """Offsets point to the last complete token before each field (exclusive count)."""
    if not new_ids or type(block)!=int or block<1:raise ValueError('empty input or invalid block')
    for seq,spans,frames in [(old_ids,field_start_old,old_frames),(new_ids,field_start_new,new_frames)]:
        if len(spans)!=len(frames) or list(spans)!=sorted(spans) or any(type(x)!=int or x<0 or x>len(seq) for x in spans):
            raise ValueError('invalid field boundaries')
    edge=first_unsafe(old_frames,new_frames)
    n=min(len(old_ids),len(new_ids)-1)
    if edge<len(old_frames):n=min(n,field_start_old[edge])
    if edge<len(new_frames):n=min(n,field_start_new[edge])
    i=0
    while i<n and old_ids[i]==new_ids[i]:i+=1
    return i//block*block

@dataclass(frozen=True,slots=True)
class Ticket:
    seq: int
    request: str
    basis: Basis=field(repr=False)
    epoch: int
    route: str

@dataclass(frozen=True,slots=True)
class Proposal:
    ticket: Ticket=field(repr=False)
    decision: Decision

class Agent:
    """One profile and fixed model/policy bundle per instance. One most recent proposal cache."""
    def __init__(self,store,roots,reader:Callable,context=('local','v1'),mode='versioned'):
        if mode not in ('rebuild','global','versioned'):raise ValueError('unsafe mode')
        if type(roots) not in (list,tuple) or not roots or any(type(k) is not str or not k for k in roots) or len(set(roots))!=len(roots):raise ValueError('unique roots required')
        self.store=store;self.roots=tuple(roots);self.reader=reader;self.mode=mode
        self.scope=self._context(context);self.generation=0;self.n=0;self.cache=None
        self.stats=Counter();self._pending={};self.intents=[]
        with store.lock:store._callbacks.append(self._invalidate)
    @staticmethod
    def _context(context):
        if type(context) is not tuple or not context or any(type(k) is not str or not k for k in context):
            raise ValueError('immutable string scope required')
        return context
    def close(self):
        with self.store.lock:
            if self._invalidate in self.store._callbacks:self.store._callbacks.remove(self._invalidate)
            self.cache=None;self._pending.clear();self.generation+=1
            self.scope=None
    def reset_context(self,context):
        with self.store.lock:
            if self.scope is None:raise RuntimeError('closed')
            self.scope=self._context(context);self.generation+=1;self.cache=None;self._pending.clear()
    def _invalidate(self,changed):
        if self.cache:
            basis=self.cache[0];proof=basis.choice.proof
            if self.mode=='global' or any(k in changed for k,v in proof):
                self.cache=None;self.stats['evictions']+=1
    def _now(self):
        if self.scope is None:raise RuntimeError('closed')
        valid=[f for f in self.store.view(self.roots) if f.text is not None]
        env=(self.scope,self.generation)
        if not valid:return Basis(env,'STOP',None)
        if len({f.text for f in valid})!=1:return Basis(env,'ASK',None)
        return Basis(env,'OK',valid[0])
    def begin(self,request,route='learned'):
        with self.store.lock:
            if type(route) is not str or not route:raise ValueError('immutable route required')
            if type(request) is not str or not request:raise ValueError('empty request id')
            if (self.scope,request) in self.store._spent:raise ValueError('already submitted')
            self.n+=1
            t=Ticket(self.n,request,self._now(),self.store.epoch,route)
            self._pending[t.seq]=t
            return t
    def _current(self,t):
        return self._now()==t.basis and (self.mode!='global' or self.store.epoch==t.epoch)
    def read(self,t):
        """Return a proposal or None to retry. Inference is deliberately outside the lock."""
        with self.store.lock:
            if self._pending.get(t.seq) is not t:return None
            if not self._current(t):
                self.stats['prefetch_reject']+=1;self._pending.pop(t.seq);return None
            basis=t.basis
            if basis.status!='OK':answer=Decision(basis.status)
            elif self.cache and self.cache[:2]==(basis,t.route):
                answer=self.cache[2];self.stats['hits']+=1
            else:answer=None
            self._pending[t.seq]=None
        if answer is None:
            try:
                answer,usage=self.reader(basis.choice.text,t.route)
                if not isinstance(answer,Decision):raise TypeError('reader must return a Decision')
            except BaseException:
                with self.store.lock:self._pending.pop(t.seq,None)
                raise
            with self.store.lock:self.stats.update(usage)
        p=Proposal(t,answer)
        with self.store.lock:
            if t.seq not in self._pending:return None
            self._pending[t.seq]=p
        return p
    def finish(self,p,*,preview=False):
        """Check and enqueue under the exact same lock. Never call an external tool here."""
        if not isinstance(p,Proposal):return False
        with self.store.lock:
            t=p.ticket
            if self._pending.get(t.seq) is not p:return False
            self._pending.pop(t.seq)
            if (self.scope,t.request) in self.store._spent:return False
            if not self._current(t):
                self.stats['commit_reject']+=1;return False
            if self.mode!='rebuild' and t.basis.status=='OK':
                self.cache=(t.basis,t.route,p.decision)
            if not preview:
                self.store._spent.add((self.scope,t.request))
                # Append only a dry-run receipt. It cannot dispatch a real-world action.
                if p.decision.action=='WRITE':
                    self.intents.append((t.request,p.decision.targets,t.basis.choice.proof))
            return True
    def resolve(self,request,route='learned',*,preview=False,attempts=3):
        with self.store.lock:
            original=self.scope,self.generation
        for i in range(attempts):
            with self.store.lock:
                if (self.scope,self.generation)!=original:
                    raise RuntimeError('changed context; start a new request')
                t=self.begin(request,route)
            p=self.read(t)
            if p is not None and self.finish(p,preview=preview):return p
        raise RuntimeError('continuous edits; no intent submitted')
