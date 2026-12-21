"""Second repair. Require an explicit predicate match to exclude a listener/self quotation."""
from reported import reporter_only
from memory2b import Memory,normalize
from memory2b.gate import question
from memory2b.risk import normal,name_match
import re
PUNCT=" ,.:，。；;：!！?？“”‘’\"'「」『』"
def confirmed_other(q):
    q=normalize(q)
    if not q['other'] or not reporter_only(q):return False
    A=name_match(normal(q['target']));B=name_match(normal(q['other']))
    action=A.sub('',normal(q['claim']),count=1).strip(PUNCT)
    if len(action)<3 or re.search(r'\b(?:i|we|my|our|he|she|her|his|they|them|their|me|us)\b|自己|本人|你|我|他|她|两者',action):return False
    found=False
    for line in q['sentences']:
        text=normal(line);a=A.search(text);b=B.search(text)
        if not a or not b or a.start()>=b.start():continue
        remainder=text[b.end():].strip(PUNCT)
        # A listener need not be the subject. Only an explicit repetition of the predicate qualifies.
        if remainder==action:
            if re.search(r"(?:told|called|informed|notified|messaged|asked|texted|emailed|contacted|提醒|打给|告知|告诉|通知)\s*$",text[:b.start()]):return False
            found=True
    return found
class ExplicitSubjectMemory(Memory):
    """No new authorizations. Only a previous affirmative WRITE may be vetoed to ASK."""
    def _after_assessment(self,q,result,write_when):
        if write_when=='T' and result.get('tag')=='T' and confirmed_other(q):
            return dict(result,action='ASK',guard=['reported_exact_other'],question=question(q))
        return result
