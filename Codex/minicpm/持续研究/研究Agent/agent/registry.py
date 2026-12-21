"""Append-only event stream and atomically refreshed local reports."""
from .common import *
class Journal:
    def __init__(self,root=OUT/'journal',*,repair=True):
        self.path=root;self.f=root/'events.jsonl'
        self.writable=repair
        if repair:
            root.mkdir(parents=True,exist_ok=True)
            with single_lock(root/'append.lock'):self._read(repair)
        else:
            if not self.f.is_file():raise FileNotFoundError(self.f)
            self._read(repair)
    def _read(self,repair):
        root=self.path
        if self.f.exists():
            raw=self.f.read_bytes()
            if raw and not raw.endswith(b'\n'):
                if not repair:raise ValueError('incomplete journal, read-only check will not repair it')
                cut=raw.rfind(b'\n')+1
                try:json.loads(raw[cut:])
                except (UnicodeDecodeError,json.JSONDecodeError):
                    atomic(root/('partial-'+str(time.time_ns())+'.bin'),raw[cut:])
                    atomic(self.f,raw[:cut])
                else:atomic(self.f,raw+b'\n')
            self.entries=rows(self.f)
        else:self.entries=[]
        self.check()
    def check(self):
        prev='0'*64
        for n,r in enumerate(self.entries):
            if r['n']!=n+1 or r['previous']!=prev or digest({k:v for k,v in r.items() if k!='hash'})!=r['hash']:
                raise ValueError('journal integrity check failed')
            prev=r['hash']
        self.last=prev
    def add(self,kind,**record):
        if not self.writable:raise ValueError('read-only journal')
        with single_lock(self.path/'append.lock'):
            # A nested stage can finish while this writer is fitting a candidate.
            # Always read the current tail while holding the same lock as the append.
            self._read(True)
            return self._append(kind,record)
    def _append(self,kind,record):
        r=dict(n=len(self.entries)+1,when=now(),event=kind,previous=self.last,detail=record)
        r['hash']=digest(r)
        with self.f.open('ab') as f:
            f.write((json.dumps(r,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode())
            f.flush();os.fsync(f.fileno())
        self.entries.append(r);self.last=r['hash']
        return r
def monitor(path,data):
    save(path/'state.json',{'updated':now(),**data})
def publish(path,text):
    atomic(path/'研究进展.md',text.rstrip()+'\n')
    target=os.environ.get('LAB_REPORT_DIR')
    if target:
        target=Path(target)
        if target.name not in ('持续研究','reports'):raise ValueError('choose a dedicated reports directory')
        atomic(target/'研究进展.md',text.rstrip()+'\n')
def brief(title,summary,body=''):
    return '# '+title+'\n\n'+now()[:19].replace('T',' ')+' 日本时间\n\n'+summary+'\n\n'+body+'\n'

