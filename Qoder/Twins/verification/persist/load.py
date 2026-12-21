"""Use the same narrowly pinned JTAG CRAM-only transport for the persistent learner."""
from pathlib import Path
import sys,json,hashlib
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
import load_b_cram as loader
loader.SVF=here.parents[1]/'Agent-B'/'persistent'/'nvb.svf'
loader.BIT=here.parents[1]/'Agent-B'/'persistent'/'twin_b.sbit'
loader.BIT_SHA='a6520b0610bd5a1773f202149b08bb6a432a6ec6024577c1a12bc37575c37af3'
loader.SVF_SHA='0ae0e1706ea7668052453cc871f7948d609a2f741c99c5278140b253522d14fe'
if __name__=='__main__':
    if sys.argv[1:]==['check']:
        print('CRAM command validation',len(loader.image()))
    else:
        loader.need(sys.argv[1:]==['load-twin-b-cram'],'explicit load required')
        loader.main()
