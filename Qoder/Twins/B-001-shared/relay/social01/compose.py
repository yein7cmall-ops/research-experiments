"""Extract only the three verified tensor functions, verbatim, into the new study."""
from pathlib import Path
import hashlib,ast
root=Path(__file__).resolve().parent
src=(root.parent/'rocm_smoke'/'scale01.py').read_bytes()
assert hashlib.sha256(src).hexdigest()=='3351693b1c11163a2f886b1de06a4492bd1681964debef136e44cfe08f6bd6b7'
lines=src.decode().splitlines(True);tree=ast.parse(src);names=['advance','teacher','listen','reply']
found={f.name:''.join(lines[f.lineno-1:f.end_lineno]) for f in ast.walk(tree) if isinstance(f,ast.FunctionDef) and f.name in names}
code=(root/'engine.in').read_text(encoding='utf8').replace('    # K01_FUNCTIONS\n',''.join(found[x] for x in names))
compile(code,'social.py','exec');(root/'social.py').write_bytes(code.encode());print('code',len(code),hashlib.sha256(code.encode()).hexdigest())
