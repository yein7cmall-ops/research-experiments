"""Scoped local storage with optimistic version checks and explicit provenance.
SQL parameters are bound. Every mutation is a short transaction. The model has no store handle.
"""
from contextlib import contextmanager
from pathlib import Path
import json, hashlib, math, secrets, sqlite3, threading, time
from .gate import validate, normalize, preflight, stopped, assess, question, InvalidRequest
from .risk import name_match,normal

class Rejected(RuntimeError):
    """A command is stale, unauthorized, or inconsistent with its recorded request."""
def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(x):
    return hashlib.sha256(canonical(x).encode('utf8')).hexdigest()
def ident(x,name):
    s=validate(x,name,160)
    if '\n' in s or '\t' in s:raise InvalidRequest('标识不能跨行')
    return s
def check_value(v):
    if not isinstance(v,(str,bool,int,float,list,dict)) or (isinstance(v,str) and not v.strip()):
        raise InvalidRequest('记忆值须为非空文本、数字、布尔值、列表或对象')
    raw=canonical(v)
    if json.loads(raw)!=v:raise InvalidRequest('记忆值必须能无损表示为 JSON')
    if len(raw.encode('utf8'))>16384:raise InvalidRequest('单个记忆值超过 16 KiB')
    return raw
_DEFAULT_TTL=900
_SCHEMA="""
CREATE TABLE IF NOT EXISTS subjects(
 scope TEXT PRIMARY KEY,enabled INTEGER NOT NULL DEFAULT 0,epoch INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS slots(
 scope TEXT NOT NULL,k TEXT NOT NULL,rev INTEGER NOT NULL DEFAULT 0,head TEXT,
 PRIMARY KEY(scope,k)
);
CREATE TABLE IF NOT EXISTS intents(
 scope TEXT NOT NULL,uid TEXT NOT NULL,ticket TEXT NOT NULL UNIQUE,k TEXT NOT NULL,
 body_hash TEXT NOT NULL,expect TEXT NOT NULL,payload TEXT,stamp REAL NOT NULL,deadline REAL NOT NULL,
 epoch INTEGER NOT NULL,rev INTEGER NOT NULL,state TEXT NOT NULL,info TEXT NOT NULL,
 PRIMARY KEY(scope,uid)
);
CREATE TABLE IF NOT EXISTS versions(
 id TEXT PRIMARY KEY,scope TEXT NOT NULL,k TEXT NOT NULL,prior TEXT,body TEXT,
 at REAL NOT NULL,origin TEXT NOT NULL,source TEXT NOT NULL,removed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS journal(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,k TEXT NOT NULL,at REAL NOT NULL,
 event TEXT NOT NULL,ref TEXT NOT NULL,reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS intent_scope_key ON intents(scope,k,state);
CREATE INDEX IF NOT EXISTS audit_by_scope ON journal(scope,seq);
CREATE TABLE IF NOT EXISTS dependencies(
 scope TEXT NOT NULL,ref TEXT NOT NULL,source_key TEXT NOT NULL,source_version TEXT NOT NULL,
 PRIMARY KEY(scope,ref,source_key)
);
CREATE INDEX IF NOT EXISTS dependency_source ON dependencies(scope,source_key,source_version);
"""
class Memory:
    """Use one trusted caller-controlled scope per user/project. Default permission is read-only."""
    def __init__(self,path=':memory:',reader=None,*,clock=time.time,ttl=_DEFAULT_TTL):
        if isinstance(ttl,bool) or not isinstance(ttl,(float,int)) or not math.isfinite(ttl) or not 0<ttl<=86400:
            raise InvalidRequest('ttl 必须在 0 至 86400 秒之间')
        self.ttl=ttl;self.clock=clock;self.reader=reader
        self.guard=threading.RLock()
        self.db=sqlite3.connect(str(path),timeout=10,isolation_level=None,check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA busy_timeout=10000')
        self.db.execute('PRAGMA foreign_keys=ON')
        if str(path)!=':memory:':self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript(_SCHEMA)
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()
    def close(self):
        with self.guard:self.db.close()
    @contextmanager
    def _transaction(self,write=True):
        with self.guard:
            self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield self.db
                self.db.commit()
            except BaseException:
                self.db.rollback();raise
    def _log(self,c,s,k,event,ref='',why=''):
        c.execute('INSERT INTO journal(scope,k,at,event,ref,reason) VALUES(?,?,?,?,?,?)',(s,k,self.clock(),event,ref,why))
    def _permission(self,c,s):
        r=c.execute('SELECT enabled,epoch FROM subjects WHERE scope=?',(s,)).fetchone()
        return (bool(r[0]),r[1]) if r else (False,0)
    def can_write(self,scope):
        with self._transaction(False) as c:return self._permission(c,ident(scope,'scope'))[0]
    def set_permission(self,scope,enabled):
        """Host-only operation. Never bind this method to generated text or retrieved documents."""
        s=ident(scope,'scope')
        if type(enabled) is not bool:raise InvalidRequest('写权限必须是布尔值')
        with self._transaction() as c:
            old,epoch=self._permission(c,s)
            if old==enabled:return {'enabled':old,'epoch':epoch}
            c.execute('INSERT INTO subjects VALUES(?,?,?) ON CONFLICT(scope) DO UPDATE SET enabled=excluded.enabled,epoch=excluded.epoch',(s,int(enabled),epoch+1))
            c.execute("UPDATE intents SET state='STALE',payload=NULL WHERE scope=? AND state IN ('PENDING','WRITE','ASK')",(s,))
            self._log(c,s,'','grant' if enabled else 'revoke')
            return dict(enabled=enabled,epoch=epoch+1)
    def _writable(self,c,s):
        allowed,epoch=self._permission(c,s)
        if not allowed:raise Rejected('当前空间没有写入授权')
        return epoch
    @staticmethod
    def _slot(c,s,k):
        r=c.execute('SELECT rev,head FROM slots WHERE scope=? AND k=?',(s,k)).fetchone()
        return (r[0],r[1]) if r else (0,None)
    def _advance(self,c,s,k):
        c.execute('INSERT INTO slots(scope,k,rev) VALUES(?,?,1) ON CONFLICT(scope,k) DO UPDATE SET rev=rev+1',(s,k))
        c.execute("UPDATE intents SET state='STALE',payload=NULL WHERE scope=? AND k=? AND state IN ('PENDING','WRITE','ASK')",(s,k))
        return self._slot(c,s,k)[0]
    def _current(self,c,s,k):
        r=c.execute('''SELECT v.id,v.body,v.at,v.origin,v.source,t.rev FROM slots t JOIN versions v ON
          v.id=t.head AND v.scope=t.scope AND v.k=t.k WHERE t.scope=? AND t.k=? AND v.removed=0''',(s,k)).fetchone()
        return None if r is None else dict(key=k,value=json.loads(r['body']),version=r['id'],rev=r['rev'],created=r['at'],origin=r['origin'],source=r['source'])
    def _depend(self,c,s,ref,deps):
        for source,version in deps.items():
            if self._slot(c,s,source)[1]!=version:raise Rejected('来源版本已改变，请重新读取')
            c.execute('INSERT INTO dependencies VALUES(?,?,?,?)',(s,ref,source,version))
    def _cascade(self,c,s,key,old):
        """Invalidate only the versions and pending proposals that read a replaced source."""
        if not old:return
        queue=[(key,old)];seen=set()
        while queue:
            k,lost=queue.pop()
            if lost in seen:continue
            seen.add(lost)
            refs=[r[0] for r in c.execute('SELECT ref FROM dependencies WHERE scope=? AND source_key=? AND source_version=?',(s,k,lost))]
            for ref in refs:
                cur=c.execute("UPDATE intents SET state='STALE',payload=NULL WHERE scope=? AND ticket=? AND state IN ('PENDING','ASK','WRITE')",(s,ref))
                if cur.rowcount:self._log(c,s,k,'stale',ref,'evidence_changed')
                v=c.execute('SELECT k,removed FROM versions WHERE scope=? AND id=?',(s,ref)).fetchone()
                if not v or v['removed']:continue
                dst=v['k'];c.execute('UPDATE versions SET removed=1,body=NULL WHERE scope=? AND id=?',(s,ref))
                if self._slot(c,s,dst)[1]==ref:
                    self._advance(c,s,dst)
                    c.execute('UPDATE slots SET head=NULL WHERE scope=? AND k=?',(s,dst))
                self._log(c,s,dst,'invalidate_derived',ref,'evidence_changed')
                queue.append((dst,ref))
    def get(self,scope,key):
        s,k=ident(scope,'scope'),ident(key,'key')
        with self._transaction(False) as c:return self._current(c,s,k)
    def snapshot(self,scope,keys=None):
        """Only active versions in this scope, never audit rows, withdrawn evidence or pending tickets."""
        s=ident(scope,'scope')
        if keys is not None:
            if not isinstance(keys,(list,tuple)) or len(keys)>256:raise InvalidRequest('keys 须为至多 256 个键的列表')
            keys=list(dict.fromkeys(ident(k,'key') for k in keys))
        with self._transaction(False) as c:
            if keys is None:keys=[r[0] for r in c.execute('SELECT k FROM slots WHERE scope=? AND head IS NOT NULL ORDER BY k',(s,))]
            return {k:v for k in keys if (v:=self._current(c,s,k)) is not None}
    def context(self,scope,keys,*,max_bytes=2048):
        """Select exact caller-specified slots. Skip whole entries that exceed budget; never truncate a value."""
        if keys is None:raise InvalidRequest('召回必须指定所需字段')
        if type(max_bytes) is not int or max_bytes<2:raise InvalidRequest('max_bytes 至少为 2')
        entries=self.snapshot(scope,keys);visible={};skipped=[]
        for k,v in entries.items():
            trial=dict(visible);trial[k]=v['value']
            if len(canonical(trial).encode('utf8'))<=max_bytes:visible=trial
            else:skipped.append(k)
        text=canonical(visible)
        return dict(data=visible,text=text,bytes=len(text.encode('utf8')),skipped=skipped,
                    versions={k:entries[k]['version'] for k in visible})
    def chat(self,scope,keys,message,*,max_bytes=2048,max_new_tokens=128):
        """Recall only requested, current values. Drop stale answers if their sources changed."""
        if self.reader is None or not callable(getattr(self.reader,'chat',None)):
            raise InvalidRequest('当前判别器没有配置文本生成接口')
        context=self.context(scope,keys,max_bytes=max_bytes)
        if not context['data']:
            return dict(text='没有可用的当前记录。',sources=[],skipped=context['skipped'],usage={'input':0,'output':0},model=None)
        out=self.reader.chat(message,context,max_new_tokens=max_new_tokens)
        fresh=self.context(scope,keys,max_bytes=max_bytes)
        if context['versions']!=fresh['versions']:raise Rejected('回答期间相关记忆发生了变化，请重新提问')
        return {**out,'versions':context['versions'],'skipped':context['skipped']}
    def _write(self,c,s,k,body,origin,ref,deps=None):
        rev,head=self._slot(c,s,k);version=secrets.token_hex(16)
        deps=deps or {}
        if k in deps:raise Rejected('目标字段不能依赖自己')
        if head:
            self._cascade(c,s,k,head)
        self._depend(c,s,version,deps)
        c.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,0)',(version,s,k,head,body,self.clock(),origin,ref))
        c.execute('UPDATE slots SET head=? WHERE scope=? AND k=?',(version,s,k))
        self._log(c,s,k,'commit',version,origin)
        return self._current(c,s,k)
    def remember(self,scope,key,value,*,expected_version=None):
        """Trusted direct user statement only. Use propose for any inference."""
        s,k=ident(scope,'scope'),ident(key,'key');body=check_value(value)
        with self._transaction() as c:
            self._writable(c,s)
            if expected_version is not None and (self._slot(c,s,k)[1] or '')!=expected_version:raise Rejected('该字段已有新版本')
            self._advance(c,s,k)
            return self._write(c,s,k,body,'explicit',digest([s,k,value]))
    def _find(self,c,s,ticket):
        r=c.execute('SELECT * FROM intents WHERE scope=? AND ticket=?',(s,ticket)).fetchone()
        if not r:raise Rejected('此空间内无对应请求')
        return r
    def _active(self,c,s,ticket,allowed):
        r=self._find(c,s,ticket)
        if r['state'] not in allowed:raise Rejected('请求状态不可用：'+r['state'])
        if self._writable(c,s)!=r['epoch'] or self._slot(c,s,r['k'])[0]!=r['rev']:raise Rejected('请求版本已过期')
        if self.clock()>=r['deadline']:raise Rejected('本次请求已经超时')
        return r
    def _view(self,r):
        info=json.loads(r['info']);state=r['state']
        if state in ('WRITE','ASK','PENDING') and self.clock()>=r['deadline']:state='EXPIRED'
        if state in ('STALE','EXPIRED','CANCEL','FAILED'):info={k:v for k,v in info.items() if k not in ('question','claim')}
        result=dict(action=state,scope=r['scope'],key=r['k'],ticket=r['ticket'],request_id=r['uid'],
                    deadline=r['deadline'],detail=info)
        if state in ('ASK','WRITE'):result['proposed']=json.loads(r['payload'])
        return result
    def status(self,scope,ticket):
        with self._transaction(False) as c:return self._view(self._find(c,ident(scope,'scope'),ident(ticket,'ticket')))
    def _after_assessment(self,q,result,write_when):
        return result
    def propose(self,scope,key,value,condition,*,request_id=None,write_when='T',origin='intent',
                auto_commit=False,expected_version=None,reader=None,dependencies=None,
                separate_records=False,read_version=None):
        """Score a bound proposal outside the SQL transaction, then revalidate its revision.
        intent = value specified by the caller. extract = value must be grounded in a target sentence.
        Documents, examples and quoted commands cannot request changes.
        """
        s,k=ident(scope,'scope'),ident(key,'key')
        if origin not in ('intent','extract'):return dict(action='IGNORE',reason='not_authorized_as_an_instruction')
        if write_when not in ('T','F') or type(auto_commit) is not bool:raise InvalidRequest('无效的操作条件')
        body=check_value(value);q=normalize(condition);uid=ident(request_id if request_id is not None else secrets.token_hex(16),'request_id')
        if dependencies is None:dependencies={}
        if not isinstance(dependencies,dict) or len(dependencies)>48:raise InvalidRequest('请提供来源版本映射')
        dependencies={ident(x,'source_key'):ident(y,'source_version') for x,y in dependencies.items()}
        if k in dependencies:raise Rejected('目标字段不能依赖自己')
        if type(separate_records) is not bool:raise InvalidRequest('separate_records 要求布尔值')
        fingerprint=digest([s,k,body,q,write_when,origin,expected_version,auto_commit,dependencies,separate_records,read_version])
        early=preflight(q)
        if origin=='extract':
            entity=name_match(normal(q['target']))
            value_name=name_match(normal(value)) if isinstance(value,str) else None
            if not value_name or not value_name.search(normal(q['claim'])) or not any(entity.search(normal(t)) and value_name.search(normal(t)) for t in q['sentences']):
                early='value_not_in_source'
        with self._transaction() as c:
            prev=c.execute('SELECT * FROM intents WHERE scope=? AND uid=?',(s,uid)).fetchone()
            if prev:
                if prev['body_hash']!=fingerprint:raise Rejected('同一请求编号不可更换内容')
                return self._view(prev)
            allowed,epoch=self._permission(c,s)
            if not allowed:return dict(action='DEFER',reason='permission_denied',scope=s,key=k)
            if read_version is not None and (self._slot(c,s,k)[1] or '')!=read_version:raise Rejected('本次合并依据的原值已变化，请重新读取')
            if expected_version is not None and (self._slot(c,s,k)[1] or '')!=expected_version:raise Rejected('目标在请求前已改变')
            rev=self._advance(c,s,k)
            ticket=secrets.token_hex(20);stamp=self.clock()
            c.execute('INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (s,uid,ticket,k,fingerprint,write_when,body,stamp,stamp+self.ttl,epoch,rev,'PENDING','{}'))
            self._depend(c,s,ticket,dependencies)
            self._log(c,s,k,'request',ticket,origin)
        try:
            if early:verdict=stopped(q,early)
            else:
                from .evidence import lacks_support
                if separate_records and lacks_support(q):
                    verdict=stopped(q,'missing_documentation')
                else:
                    call=reader or self.reader
                    if call is None:raise InvalidRequest('没有配置 2B 判别器')
                    verdict=assess(q,call,write_when=write_when)
                    if verdict['action']=='WRITE':
                        candidate=self._after_assessment(q,dict(verdict),write_when)
                        if candidate.get('action') not in ('ASK','WRITE'):
                            raise Rejected('复核只能保留写入或转为追问')
                        if candidate['action']=='ASK':
                            verdict.update(action='ASK',reason='insufficient_support',
                                           guard=list(candidate.get('guard',[])),pre_guard='WRITE',
                                           question=question(q))
            verdict.update(origin=origin,evidence_hash=digest(q),claim=q['claim'],write_when=write_when)
            if verdict['action']=='ASK' and early:
                verdict['question']='请补充明确指向目标和候选值的有效证据，再提交新请求。' if q['lang']=='zh' else 'Please resubmit with evidence for the target and proposed value.'
                verdict['requires_resubmit']=True
            with self._transaction() as c:
                row=self._active(c,s,ticket,('PENDING',));current=self._current(c,s,k)
                if verdict['action']=='WRITE' and current and canonical(current['value'])!=body and expected_version is None:
                    verdict.update(action='ASK',reason='would_replace',question=question(q)+' 此项已有不同的值。若要覆盖，请同时明确确认替换。',
                                   replacing=current['version'])
                if verdict['action']=='ASK' and current and canonical(current['value'])!=body:
                    verdict['replacing']=current['version']
                c.execute('UPDATE intents SET state=?,info=?,payload=? WHERE scope=? AND ticket=?',
                         (verdict['action'],canonical(verdict),body if verdict['action'] in ('ASK','WRITE') else None,s,ticket))
                self._log(c,s,k,'judged',ticket,verdict['reason'])
                if auto_commit and verdict['action']=='WRITE':self._commit_tx(c,s,ticket,'model_checked')
                return self._view(self._find(c,s,ticket))
        except BaseException:
            with self._transaction() as c:
                cur=c.execute("UPDATE intents SET state='FAILED',payload=NULL WHERE scope=? AND ticket=? AND state='PENDING'",(s,ticket))
                if cur.rowcount:self._log(c,s,k,'failure',ticket,'no_write')
            raise
    def _commit_tx(self,c,s,ticket,origin):
        r=self._active(c,s,ticket,('WRITE',))
        deps={z[0]:z[1] for z in c.execute('SELECT source_key,source_version FROM dependencies WHERE scope=? AND ref=?',(s,ticket))}
        value=self._write(c,s,r['k'],r['payload'],origin,r['body_hash'],deps)
        info=json.loads(r['info']);info['committed_version']=value['version']
        c.execute("UPDATE intents SET state='COMMITTED',info=?,payload=NULL WHERE ticket=? AND scope=?",(canonical(info),ticket,s))
        return value
    def commit(self,scope,ticket):
        s=ident(scope,'scope');t=ident(ticket,'ticket')
        with self._transaction() as c:
            row=self._active(c,s,t,('WRITE',));info=json.loads(row['info'])
            return self._commit_tx(c,s,t,'user_confirmed' if info.get('confirmed') else 'model_checked')
    def answer(self,scope,ticket,answer,*,confirm_replace=False,auto_commit=False):
        """Accept a direct answer about the original condition from a trusted UI, not free-form model output."""
        if answer not in ('T','F','U') or type(confirm_replace) is not bool or type(auto_commit) is not bool:raise InvalidRequest('请选择 T、F 或 U')
        s=ident(scope,'scope');t=ident(ticket,'ticket')
        with self._transaction() as c:
            r=self._active(c,s,t,('ASK',));info=json.loads(r['info'])
            if info.get('requires_resubmit'):raise Rejected('请补全证据，并以新的请求编号重试')
            if answer=='U':return self._view(r)
            yes=answer==r['expect']
            if yes and info.get('replacing') and not confirm_replace:raise Rejected('请明确确认是否替换已有值')
            state='WRITE' if yes else 'CANCEL'
            info.update(confirmed=True,reply=answer,reason='explicit_answer',question=None)
            c.execute('UPDATE intents SET state=?,payload=?,info=? WHERE scope=? AND ticket=?',
                      (state,r['payload'] if yes else None,canonical(info),s,t))
            self._log(c,s,r['k'],'answer',t,state)
            if yes and auto_commit:self._commit_tx(c,s,t,'user_confirmed')
            return self._view(self._find(c,s,t))
    def cancel(self,scope,ticket):
        s=ident(scope,'scope');t=ident(ticket,'ticket')
        with self._transaction() as c:
            r=self._find(c,s,t)
            if r['state'] not in ('PENDING','ASK','WRITE'):raise Rejected('该请求已经结束')
            c.execute("UPDATE intents SET state='CANCEL',payload=NULL WHERE scope=? AND ticket=?",(s,t))
            self._log(c,s,r['k'],'cancel',t,'explicit')
            return self._view(self._find(c,s,t))
    def invalidate(self,scope,key):
        """Discard pending inference/preview when the host receives a correction or new evidence."""
        s,k=ident(scope,'scope'),ident(key,'key')
        with self._transaction() as c:
            self._writable(c,s);rev=self._advance(c,s,k);self._log(c,s,k,'invalidate')
            return rev
    def withdraw(self,scope,key,version):
        """Withdraw exactly one version. A superseded version cannot overwrite a newer one."""
        s,k=ident(scope,'scope'),ident(key,'key');version=ident(version,'version')
        with self._transaction() as c:
            self._writable(c,s)
            v=c.execute('SELECT * FROM versions WHERE scope=? AND k=? AND id=?',(s,k,version)).fetchone()
            if not v or v['removed']:raise Rejected('版本不存在或已撤回')
            head=self._slot(c,s,k)[1]
            c.execute('UPDATE versions SET removed=1,body=NULL WHERE scope=? AND k=? AND id=?',(s,k,version))
            self._cascade(c,s,k,version)
            if head==version:
                prev=v['prior']
                while prev:
                    prior=c.execute('SELECT removed,prior FROM versions WHERE scope=? AND k=? AND id=?',(s,k,prev)).fetchone()
                    if prior is None:raise Rejected('版本链不完整')
                    if not prior['removed']:break
                    prev=prior['prior']
                self._advance(c,s,k);c.execute('UPDATE slots SET head=? WHERE scope=? AND k=?',(prev,s,k))
            self._log(c,s,k,'withdraw',version)
            return self._current(c,s,k)
    def from_memory(self,scope,key,value,*,sources,target,claim,other='',lang=None,aliases=None,
                    separate_records=False,**options):
        """Supply the reader with the current text of explicitly chosen source slots only."""
        if not isinstance(sources,(list,tuple)) or not sources or len(sources)>48:
            raise InvalidRequest('请指定 1 到 48 个证据字段')
        names=list(dict.fromkeys(ident(x,'source') for x in sources))
        s,k=ident(scope,'scope'),ident(key,'key')
        if options.get('origin','intent') not in ('intent','extract'):
            return dict(action='IGNORE',reason='not_authorized_as_an_instruction')
        with self._transaction() as c:
            if not self._permission(c,s)[0]:return dict(action='DEFER',reason='permission_denied',scope=s,key=k)
            entries={x:v for x in names if (v:=self._current(c,s,x)) is not None}
            if len(entries)!=len(names):
                self._advance(c,s,k);self._log(c,s,k,'missing_source')
                return dict(action='ASK',reason='missing_source',missing=[x for x in names if x not in entries])
        if not all(isinstance(v['value'],str) for v in entries.values()):
            raise InvalidRequest('证据字段需要保存完整的事实文本')
        q=dict(target=target,other=other,claim=claim,lang=lang,sentences=[v['value'] for v in entries.values()],aliases=aliases)
        if type(separate_records) is not bool:raise InvalidRequest('separate_records 要求布尔值')
        if separate_records:
            from .scope import independent
            q,reason=independent(q)
            if reason=='independent':
                original=normalize(dict(target=target,other=other,claim=claim,lang=lang,sentences=[v['value'] for v in entries.values()],aliases=aliases))
                index=[x.rstrip('；;').strip() for x in original['sentences']].index(q['sentences'][0])
                entries={names[index]:entries[names[index]]}
        deps={k:v['version'] for k,v in entries.items()}
        return self.propose(scope,key,value,q,dependencies=deps,separate_records=separate_records,**options)
    def pending(self,scope,limit=100):
        s=ident(scope,'scope')
        if type(limit) is not int or not 1<=limit<=500:raise InvalidRequest('limit 必须在 1 至 500 之间')
        with self._transaction(False) as c:
            rows=c.execute("SELECT * FROM intents WHERE scope=? AND state IN ('WRITE','ASK','PENDING') AND deadline>? ORDER BY stamp DESC LIMIT ?",(s,self.clock(),limit))
            return [self._view(row) for row in rows]
    def forget(self,scope,key,*,expected_version=None):
        """Forget the entire field, unlike withdrawing one version, which may restore a prior value."""
        s,k=ident(scope,'scope'),ident(key,'key')
        with self._transaction() as c:
            self._writable(c,s)
            if expected_version is not None and self._slot(c,s,k)[1]!=expected_version:raise Rejected('当前版本已变，请重新选择')
            versions=[r[0] for r in c.execute('SELECT id FROM versions WHERE scope=? AND k=? AND removed=0',(s,k))]
            self._advance(c,s,k)
            for uid in versions:self._cascade(c,s,k,uid)
            c.execute('UPDATE versions SET body=NULL,removed=1 WHERE scope=? AND k=?',(s,k))
            c.execute('UPDATE slots SET head=NULL WHERE scope=? AND k=?',(s,k))
            c.execute("UPDATE intents SET payload=NULL,info='{}',state='STALE' WHERE scope=? AND k=?",(s,k))
            self._log(c,s,k,'forget')
            return dict(forgotten=len(versions),key=k)
    def history(self,scope,key=None,limit=50):
        s=ident(scope,'scope')
        if type(limit) is not int or not 1<=limit<=500:raise InvalidRequest('limit 必须在 1 至 500 之间')
        with self._transaction(False) as c:
            if key is None:rows=c.execute('SELECT * FROM journal WHERE scope=? ORDER BY seq DESC LIMIT ?',(s,limit))
            else:rows=c.execute('SELECT * FROM journal WHERE scope=? AND k=? ORDER BY seq DESC LIMIT ?',(s,ident(key,'key'),limit))
            return [dict(r) for r in rows]
    def explain(self,scope,key):
        """Return direct provenance and the reason a committed value was accepted, never old values."""
        s,k=ident(scope,'scope'),ident(key,'key')
        with self._transaction(False) as c:
            current=self._current(c,s,k)
            if current is None:return None
            deps=[dict(key=row[0],version=row[1]) for row in c.execute(
                'SELECT source_key,source_version FROM dependencies WHERE scope=? AND ref=? ORDER BY source_key',
                (s,current['version']))]
            fields={}
            if current['origin']!='explicit':
                for row in c.execute("SELECT uid,info FROM intents WHERE scope=? AND k=? AND body_hash=? AND state='COMMITTED'",(s,k,current['source'])):
                    info=json.loads(row['info'])
                    if info.get('committed_version')==current['version']:
                        fields={x:info[x] for x in ('reason','model','model_action','claim','write_when','reply','confirmed','evidence_hash','second_tag','tokens') if x in info}
                        fields['request_id']=row['uid'];break
            return {'key':k,'version':current['version'],'origin':current['origin'],'dependencies':deps,'decision':fields}
