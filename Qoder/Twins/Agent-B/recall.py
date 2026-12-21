"""B: hardware-backed incremental learning. No reset, reseed or simulation fallback."""
import sys
from recall_nv import main

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('停止：'+str(exc),file=sys.stderr)
        sys.exit(1)
