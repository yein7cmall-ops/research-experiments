"""Fix a result-field name collision after all 30 fold files were saved. Predictions are unchanged."""
from audit import HERE,stable,get,sha,wrote
from verify_audit import run
names=['plan.json','audit.py','input_receipt.json','features.json.gz','v2_results.json']
freeze=stable(HERE/'audit_final_lock.json',{name:sha(HERE/name) for name in names})
results=[get(HERE/f'repeat{i}.json')['primary'] for i in range(5)]
stable(HERE/'result.json',dict(lock=freeze,repeat=results,writing=wrote()))
run()
