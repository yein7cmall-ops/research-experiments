"""BGRW2: only the pinned, tested volatile configuration. No flash or EEPROM pins."""
from pathlib import Path
import sys,json,hashlib
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parents[1]/'verification'))
import load_b_cram as L
p=R/'release_e9ec06c395';meta=json.loads((p/'manifest.json').read_bytes());L.BIT=p/'twin_b.sbit';L.SVF=p/'growth.svf'
L.BIT_SHA='e9ec06c395a26a7fc9677772441705bb50439e88a6d4d642ddfe522305ffd4d2'
L.SVF_SHA='a03105ac54c2b714e100ad28654fd62cdf7f10c29c7e76aaf48316bc0feaf46c'
L.need(meta['bit']==L.BIT_SHA and meta['svf']==L.SVF_SHA and all(hashlib.sha256((R/f).read_bytes()).hexdigest()==s for f,s in meta['sources'].items()),'input mismatch')
L.need(sorted(meta['ports'])==sorted([['clk','input','R4'],['reset_n','input','U7'],['uart_tx','output','D17'],['uart_rx','input','E14']]),'pin mismatch')
L.need(json.loads((R/'simulation.json').read_bytes())['inputs']=={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in R.glob('*.v')},'untested build')
if __name__=='__main__':
 if sys.argv[1:]==['check']:print('validated volatile bytes',len(L.image()))
 else:
  L.need(sys.argv[1:]==['load-twin-b-cram'],'explicit load mode required');L.main()
