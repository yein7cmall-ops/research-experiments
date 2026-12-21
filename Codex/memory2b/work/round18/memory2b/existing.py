"""Bridge for the project's value.parse() and Readout. The parser stays in the host application."""
import re
from .risk import normal,name_match
from .gate import normalize,InvalidRequest

def prepare_schedule(lines,aliases,parse):
    """Parse user turns and resolve a two-object bilingual directory before invoking the model."""
    if not isinstance(lines,list) or not lines or any(not isinstance(x,str) or not x.strip() for x in lines):
        raise InvalidRequest('需要按时间顺序排列的用户消息')
    view,change=parse(lines)
    key=view.get('target')
    if view.get('status')!='READ':
        decision=view.get('status')
        return {'action':decision if decision in ('CANCEL','DEFER','ASK') else 'ASK',
                'key':key,'reason':change.get('reason') or 'upstream_decision'}
    cond=view.get('rule',{})
    if not key or not change.get('fields') or {cond.get('yes'),cond.get('no')}!={'WRITE','CANCEL'}:
        return {'action':'ASK','key':key,'reason':'missing_rule_or_fields'}
    if not isinstance(aliases,(list,tuple)) or len(aliases)!=2 or any(not isinstance(g,(list,tuple)) or not g or any(not isinstance(v,str) or not v.strip() for v in g) for g in aliases):
        return {'action':'ASK','key':key,'reason':'missing_directory'}
    text=cond['h'];lang='zh' if re.search('[一-鿿]',text) else 'en'
    entries=[(i,n) for i,g in enumerate(aliases) for n in g if name_match(normal(n)).match(normal(text))]
    if len(entries)!=1:return {'action':'ASK','key':key,'reason':'ambiguous_names'}
    i,target=entries[0];other=aliases[1-i][0 if lang=='zh' else -1]
    q=normalize({'claim':text,'target':target,'other':other,'lang':lang,'aliases':[aliases[i],aliases[1-i]],'evidence':view['e']})
    return {'action':'READ','key':key,'condition':q,'value':change['fields'],'write_when':'T' if cond['yes']=='WRITE' else 'F'}

def propose_schedule(store,scope,lines,aliases,parse,*,request_id=None,auto_commit=False):
    """External service writes are never performed. A successful proposal concerns the local slot only."""
    if not store.can_write(scope):return {'action':'DEFER','reason':'permission_denied'}
    row=prepare_schedule(lines,aliases,parse)
    if row['action']!='READ':
        if row.get('key'):store.invalidate(scope,row['key'])
        return row
    fields=row['value'];current=store.get(scope,row['key'])
    if current:
        if not isinstance(current['value'],dict):
            return {'action':'ASK','key':row['key'],'reason':'incompatible_stored_value'}
        fields={**current['value'],**fields}
    return store.propose(scope,row['key'],fields,row['condition'],write_when=row['write_when'],
                         request_id=request_id,auto_commit=auto_commit,read_version=current['version'] if current else '')
