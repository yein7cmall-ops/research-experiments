"""Local integration test. Stop the loopback server in finally and discard the test DB."""
from pathlib import Path
import sys,tempfile,threading,subprocess,shutil
folder=Path(__file__).resolve().parent
app=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else folder/'product'
sys.path.insert(0,str(app))
from memory2b.host import open_store
from memory2b.web import Server
with tempfile.TemporaryDirectory(prefix='m2b-web-') as tmp,open_store(Path(tmp)/'example.sqlite3') as store,Server(store) as srv:
    thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    try:
        print('Temporary smoke test',srv.origin,flush=True)
        subprocess.run([shutil.which('node'),str(folder/'browser_qa.mjs'),srv.origin,str(folder)],check=True,timeout=220)
    finally:srv.shutdown();thread.join()
