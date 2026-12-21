"""Verified volatile load, using the existing single-board FT2232H-A transport."""
from pathlib import Path
import sys,json,hashlib
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'verification'))
import load_b_cram as L
p=R/'release_7fc994f6fd';meta=json.loads((p/'manifest.json').read_bytes());L.BIT=p/'twin_b.sbit';L.SVF=p/'growth.svf'
L.BIT_SHA='7fc994f6fdd9886f7f6f3d064a7fbabe39029fd7d5e015997de107dc0d88cd8b'
L.SVF_SHA='98c5fa91a5994a13c49b81c8a8483c9cf141be3d031ccaaaec689a6df51127ba'
L.need(meta['bit']==L.BIT_SHA and meta['svf']==L.SVF_SHA and all(hashlib.sha256((R/f).read_bytes()).hexdigest()==s for f,s in meta['sources'].items()),'input mismatch')
L.need(sorted(meta['ports'])==sorted([['clk','input','R4'],['reset_n','input','U7'],['uart_tx','output','D17'],['uart_rx','input','E14']]),'pin mismatch')
if __name__=='__main__':
 if sys.argv[1:]==['check']:print('validated volatile bytes',len(L.image()))
 else:
  L.need(sys.argv[1:]==['load-twin-b-cram'],'explicit load mode required');L.main()
