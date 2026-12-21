from r19_rule import read,H,J,uid,entries,parse,apply,save,Path
from r17_prepare import mk_zip

D=Path('runs/R19');P=Path('runs/R18');SOURCE=Path('runs/R17/identity/source.json')

def main():
    data=read(P/'blind.json');table=entries(data);head=data[0].split('\n· ')[0]
    for p,group in table.items():
        for k,q in group.items():assert k==uid(apply(head,p,q))
    assert parse('X:按时间；Y:看情况')==['按时间','看情况'] and parse('X:没区别；Y:没区别')is None
    prior=J(dict(head=head,pairs=sorted(table,key=uid)));save(D/'old.json',prior)
    spec=dict(experiment='R19_1',queue=H((P/'blind.json').read_bytes()),old=H(prior),worker=H(Path('r19_rule.py').read_bytes()),telemetry=H(Path('telemetry.py').read_bytes()),source=H(SOURCE.read_bytes()),deadline=1797624635,
        prior=H((P/'amd15/metrics.json').read_bytes()),purpose='Does writing a domain-neutral distinction from old episodes transfer better than retaining their content? Retrospective mechanism probe using seen R18 materials. Not independent evidence or public SOTA.',
        intervention='One greedy maximum 80-token write per old contrast by frozen MiniCPM5-15B-A2.5B. No new-world target query in generation or old replay. No resampling. Re-use for 8 cases. Read with exactly the frozen R18 pointer-raw template at one call per new input. Unchanged two-clause wording in three-clause material for comparability, a limitation.',
        replay='Two separate readback tests on each old pair, aggregate status is diagnostic only and never chooses or replaces an answer. Neither verification result nor any paired target scores used in prediction. Malformed records count wrong. No fallback. No other scoring or retry.',
        comparisons=['frozen R18 raw pointer, same lookup, original old clauses','shifted control next pair in hash order, no query selection'],
        unit='All 8 new cases correct per inferred condition. 120 distinct conditions in 40 material clusters, 4 author strata. Do not double count swapped labels.',
        pass_gate='>=50% complete, >=95% parse and old-pair verification, gain >.02, lower simultaneous interval >0 over both controls, 20000 grouped bootstrap seed 1919. Diagnostics separate from claim. A new independent replication still mandatory if passed.')
    payload=J(spec);save(D/'spec.json',payload);blob=mk_zip({'old.json':prior,'r19_rule.py':Path('r19_rule.py').read_bytes(),'telemetry.py':Path('telemetry.py').read_bytes(),'spec.json':payload});save(D/'blind19.zip',blob)
    print('R19 frozen',len(table),len(blob),H(blob),H(payload))
if __name__=='__main__':main()
