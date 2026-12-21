from pathlib import Path
import sys,json,os,zipfile,shutil,subprocess,tempfile,hashlib
root=Path(__file__).resolve().parent
project=root/'product';out=root.parent.parent/'outputs';app=out/'拾忆2B'
wheel=out/'memory2b-1.0.0-py3-none-any.whl'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    paths=sorted(p.relative_to(project) for p in project.rglob('*') if p.is_file() and '__pycache__' not in p.parts and 'data' not in p.parts)
    assert all(p.suffix not in ('.db','.log','.sqlite3','.pyc') for p in paths)
    for path in paths:
        dest=app/path;dest.parent.mkdir(exist_ok=True,parents=True)
        if not dest.is_file() or digest(dest)!=digest(project/path):shutil.copy2(project/path,dest)
        assert digest(dest)==digest(project/path)
    with zipfile.ZipFile(out/'拾忆2B完整程序.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=8) as archive:
        for path in paths:archive.write(app/path,'拾忆2B/'+path.as_posix())
    with tempfile.TemporaryDirectory(prefix='m2b-package-') as td:
        temp=Path(td);env={**os.environ,'PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_NO_INDEX':'1','PIP_NO_CACHE_DIR':'1','PYTHONDONTWRITEBYTECODE':'1'}
        shutil.copytree(project,temp/'src')
        build=subprocess.run([sys.executable,'-X','utf8','-B','-m','pip','wheel','--no-index','--no-build-isolation','--no-deps','.','--wheel-dir',str(temp/'wheels')],cwd=temp/'src',env=env,capture_output=True,text=True,encoding='utf8',errors='replace')
        if build.returncode!=0:print(build.stdout[-1400:],build.stderr[-1400:]);raise RuntimeError('wheel build failed')
        shutil.copy2(temp/'wheels'/wheel.name,wheel)
        with zipfile.ZipFile(wheel) as archive:
            for path in paths:
                if path.parts[0]=='memory2b':
                    assert archive.read(path.as_posix())==(project/path).read_bytes()
            assert not any('/data/' in k or k.endswith('.sqlite3') for k in archive.namelist())
        dest=temp/'isolated'
        subprocess.run([sys.executable,'-X','utf8','-B','-m','pip','install','--disable-pip-version-check','--no-index','--no-deps','--target',str(dest),str(wheel)],cwd=temp,env=env,check=True)
        env['PYTHONPATH']=str(dest)
        for name in ('examples.jsonl','test_memory.py','demo_live.py'):shutil.copy2(project/name,temp/name)
        check=subprocess.run([sys.executable,'-X','utf8','-B',str(temp/'test_memory.py')],cwd=temp,env=env,capture_output=True,text=True,encoding='utf8',errors='replace')
        print('wheel test',check.returncode,check.stderr[-560:],flush=True)
        if check.returncode:raise RuntimeError('wheel tests failed')
        assert 'skipped' not in check.stderr
        with zipfile.ZipFile(out/'拾忆2B完整程序.zip') as archive:
            for p in paths:assert archive.read('拾忆2B/'+p.as_posix())==(project/p).read_bytes()
            archive.extractall(temp/'unpacked')
        chk=subprocess.run([sys.executable,'-X','utf8','-B','test_memory.py'],cwd=temp/'unpacked'/'拾忆2B',capture_output=True,encoding='utf8',text=True)
        assert chk.returncode==0 and 'skipped' not in chk.stderr,chk.stderr[-500:]
        print('unpacked test',chk.stderr[-100:])
        report=dict(files={path.as_posix():digest(project/path) for path in paths},wheel=digest(wheel),zip=digest(out/'拾忆2B完整程序.zip'),wheel_tests=check.stderr.split('Ran ')[-1].split(' tests')[0])
        (root/'package_receipt.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('published',len(paths),wheel.stat().st_size)
if __name__=='__main__':main()
