"""Witness the actual UART. No chat, no edits to persistent memories, no flash operations."""
import sys,json,hashlib,secrets
from pathlib import Path
from datetime import datetime
from serial.tools.list_ports import comports
HERE=Path(__file__).resolve().parent
B=HERE.parent/'Agent-B'
sys.path.insert(0,str(B))
import recall

def check(ok,why):
    if not ok:raise RuntimeError(why)

def main():
    path=Path(sys.argv[1]).resolve()
    check(path.parent==HERE and path.name.startswith('cram_'),'required load record')
    record=json.loads(path.read_bytes())
    check(record['done'] and record['sbit']==hashlib.sha256((B/'board/twin_b.sbit').read_bytes()).hexdigest(),'no successful B load')
    check(0<=(datetime.now().astimezone()-datetime.fromisoformat(record['finish'])).total_seconds()<1800,'stale load')
    check([(p.device,p.location) for p in comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'UART changed')
    prior=recall.state();check(prior['turn']==0,'requires a fresh B state')
    a,b=secrets.SystemRandom().sample(range(16),2);x,y=1<<a,1<<b
    # Every packet must return the TWB1 protocol, its sequence number, mask and a valid checksum.
    # No synaptic test until the identity check has succeeded. End with the actual starting weights.
    nonce=secrets.randbits(16)
    inputs=[(0,nonce),(4,0),(1,x),(2,x|y),(1,x),(3,x|y),(1,x),(4,0)]
    cards=recall.DATA['记忆'];inputs.extend((2,recall.mask(r['线索'])) for r in cards);inputs.extend([(1,x),(1,y)])
    rows=[]
    for pair,times in zip(inputs,recall.physical(inputs,'COM13'),strict=True):
        rows.append({'op':pair[0],'bits':pair[1],'times':times})
    check([r['times'] for r in rows]==list(recall.simulate(inputs)),'board response disagrees with RTL reference')
    trace=[rows[i]['times'][b] for i in [2,4,6]]
    check(trace==[48,44,48],'plasticity did not change readout')
    check(prior==recall.state(),'conversation unexpectedly changed')
    stamp=datetime.now().astimezone();proof={'utcOffsetTime':stamp.isoformat(),'load':path.name,'transport':'CH340 COM13 115200 8N1','validatedSignature':'TWB1','synapse':[a,b],'before_associate_weaken':trace,'memoryMasksRestored':len(cards),'turn':prior['turn'],'frames':rows}
    dest=HERE/('board_'+stamp.strftime('%Y%m%d_%H%M%S')+'.json')
    with dest.open('x',encoding='utf8') as f:json.dump(proof,f,indent=2)
    print('TWB1 replies',len(rows),'non-text pulse test',a,b,trace,'restored',len(cards),'dialogue turns',prior['turn'],dest)

if __name__=='__main__':main()
