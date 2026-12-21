from pathlib import Path
import sys,json,zipfile,subprocess,tempfile,hashlib
base=Path(__file__).resolve().parent
origin=base/'verified';out=base.parent.parent/'outputs'
sys.path.insert(0,str(origin))
from render import render
render(out/'泛化复核.html')
dest=out/'泛化复核代码与逐题结果.zip'
with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as ar:
    for p in sorted(origin.glob('*')):
        if p.is_file() and p.suffix in ['.py','.json','.html','.md','.gz']:ar.write(p,'generalization/'+p.name)
    body=(out/'泛化复核.html').read_text('utf8')
    body=body.replace('<a href="./泛化复核代码与逐题结果.zip">复核代码和逐题结果 ↘</a><a href="./拾忆记忆实验室.html">返回上轮记忆实验室 ↗</a>','<a href="./README.md">查看复核方法 ↗</a>')
    ar.writestr('generalization/泛化复核.html',body.encode('utf8'))
print('size',dest.stat().st_size,flush=True)
with tempfile.TemporaryDirectory(dir=base,prefix='recall-check-') as tmp:
    with zipfile.ZipFile(dest) as z:assert z.testzip() is None;z.extractall(tmp)
    wd=Path(tmp)/'generalization'
    for script in ['verify_audit.py','audit.py']:
        print('running',script,flush=True)
        res=subprocess.run([sys.executable,'-X','utf8','-B',script],cwd=wd,capture_output=True,encoding='utf8',timeout=320)
        print(res.stdout[-500:],res.stderr[-500:],flush=True);assert not res.returncode
print('all passed')
