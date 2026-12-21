from pathlib import Path
import datetime as dt,contextlib,hashlib,io,json,os,random,sys,time,uuid,gzip
ROOT=Path(__file__).resolve().parent.parent
SOURCE=ROOT/'source'
ST=SOURCE/'stale'/'release'
OUT=ROOT/'workspace'
OUT.mkdir(parents=True,exist_ok=True)
JST=dt.timezone(dt.timedelta(hours=9))
def now():return dt.datetime.now(JST).isoformat(timespec='seconds')
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def load(path):return Path(path).read_text(encoding='utf-8-sig')
def read(path):return json.loads(load(path))
def rows(path):
    path=Path(path)
    with (gzip.open(path,'rt',encoding='utf-8-sig') if path.suffix=='.gz' else path.open(encoding='utf-8-sig')) as f:
        return [json.loads(x) for x in f if x.strip()]
def atomic(path,body):
    path=Path(path);path.parent.mkdir(exist_ok=True,parents=True)
    temp=path.with_suffix('.'+uuid.uuid4().hex[:12]+'.tmp')
    with temp.open('wb') as f:
        f.write(body.encode('utf8') if isinstance(body,str) else body)
        f.flush();os.fsync(f.fileno())
    for i in range(9):
        try:os.replace(temp,path);return
        except PermissionError:time.sleep(.045*(i+1))
    os.replace(temp,path)
def save(path,data):atomic(path,json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+'\n')
def write_rows(path,records):
    b=''.join(json.dumps(r,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n' for r in records).encode()
    atomic(path,gzip.compress(b,compresslevel=5,mtime=0) if str(path).endswith('.gz') else b)
def identifier(v):return hashlib.sha256(v.encode()).hexdigest()[:16]
def low_priority():
    if os.name=='nt':
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1),0x4000)
    else:
        try:os.nice(8)
        except OSError:pass
def set_local(threads=2):
    for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
        os.environ[key]=str(threads)
    os.environ.update(HF_HUB_OFFLINE='1',TOKENIZERS_PARALLELISM='false',PYTHONUTF8='1')
@contextlib.contextmanager
def single_lock(path):
    path=Path(path);path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('a+b') as f:
        if not f.tell():f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def check_stop(finish):
    return (OUT/'STOP').exists() or time.time()>=finish

