"""Independent veto for explicit reported speech. No inference for an omitted subject."""
import re
from memory2b import Memory,normalize
from memory2b.gate import question
from memory2b.risk import normal,name_match
# The grammar identifies a named reporter and the explicit subject of the reported fact.
ZH_VERB=r'(?:转告|转述|通知|透露|告诉|说|回复|告知|发来消息|发消息|向.{0,6}报告|确认|写道|来信|留言|提到|报告|表示|发帖|说明|解释|发信|汇报|补充|捎来消息|传话|说起|提醒|宣布|来电|通报|复述|转发|发言|来消息|给.{0,5}带话|报信)'
EN_VERB=r'(?:told|tells|says?|said|informed|informs|reported|reports|adds?|added|wrote|writes|texted|texts|called|mentioned|mentions|confirmed|confirms|relayed|relays|explained|explains|announced|announces|noted|notes|updated|notified|notifies|messaged|emailed|replied|shared|posted|forwarded|passed (?:on|along)|sent (?:word|a message|a note)|clarified|tweeted|reminded)'
ZH_SETUP=r'(?:替|代为|受.{0,10}委托|帮.{0,12}(?:转|捎|传|报|带|说|回复|通知)|请.{0,12}(?:代|报|传|转|捎|带|告|知|回复|通知)|所托|传话|捎话|发言人|转达|传个话|消息来源|联系人)'
EN_SETUP=r'\b(?:on behalf of|spokesperson|messenger|speaking for|passing (?:a|the) message|contact person|asked .{1,38} to (?:tell|notify|inform|pass|relay|report|speak|contact|forward|give|let))\b'
LINKED=re.compile(r'(?:双方|都已|两人|两位|同样|自己也|同时也|两家|一起|一样|各自|都一样|同一天|俩人|和我|以及|\b(?:both|we|along with|as well|also|together|too|each|neither|same as|following suit)\b)',re.I)
def reporter_only(q):
    """Only veto when ALL mentions of the target introduce a fact explicitly about someone else.
    Additional direct support, shared subjects, corrections and unbound sentences keep the existing decision.
    """
    q=normalize(q)
    if not q['other']:return False
    a,b=map(normal,[q['target'],q['other']]);lhs=name_match(a);rhs=name_match(b)
    claim=normal(q['claim'])
    if rhs.search(claim) or not lhs.match(claim):return False
    if re.search(r'表示|转告|收到消息|证实|告诉|传话|宣布|报告称|留言|通知了|说过|\b(?:told|says?|said|reported|relayed|notified|emailed|spoke|message|confirmed|wrote)\b',claim,re.I):return False
    yes=False
    for raw in q['sentences']:
        s=normal(raw).strip(' ,，。!！.；;“”"’‘')
        if LINKED.search(s):return False
        A=list(lhs.finditer(s));B=list(rhs.finditer(s))
        if not A:
            if not B:return False
            continue
        if len(A)!=1 or len(B)!=1:return False
        start=A[0];subject=B[0]
        before=s[:start.start()].strip();between=s[start.end():subject.start()]
        after=s[subject.end():].strip(" ,:.，。：;；!！?？“”\"'‘’")
        if start.start()<subject.start() and after:
            # Prefix, agent and reporting verb must be the whole introductory clause.
            if re.fullmatch(r'(?:刚才|随后|后来|今天|昨日|刚刚|另据|据|听|按照|根据|消息来自|我听|刚收到|由)?',before) and (
                re.fullmatch(r'(?:刚|刚刚|后来|随后|还|向我|向大家|在群里|私下|亲口|又|特地|今天|发短信|打电话|来电|回信|刚才|发来|给我|对我|跟我|给大家){0,4}'+ZH_VERB+r'(?:我们|我|大家|给我|了|说|称|道|提到|消息|内容|如下|的是|的话|的消息|发来的消息|写的|所说|透露){0,4}[\s:，,。“"‘’、-]*',between) or
                before in ('据','根据','听','按照','我听') and re.fullmatch(r'(?:的消息|的说法|发来的消息|所说|说|称|的通知|的转述|的来信|所述|透露|介绍)?[\s:，,。“"‘’、-]+',between)):
                yes=True;continue
            if re.fullmatch(r'(?:yesterday|today|later|then|earlier|just now|in a message|in an email|this morning)?[ ,]*',before) and re.fullmatch(
                r"[\s,]+(?:(?:just|later|recently|personally|then|finally|privately|has|had|also|briefly|only|again)\s+){0,3}"+EN_VERB+r"""(?:\s+(?:me|us|everyone|the team|the office|the group|the coordinator|the organizer|a note|this morning|yesterday|today|the news|an update|word|that|saying|by email|in an email|to us)){0,5}[\s,:“"'‘’-]*""",between):
                yes=True;continue
            if before in ('according to','in a note from','in a message from','as reported by','as confirmed by','as relayed by','as stated by') and re.fullmatch(r"""[\s,:“"'‘’-]+""",between):
                yes=True;continue
        if re.search(ZH_SETUP+'|'+EN_SETUP,s,re.I):
            # Only bare role assignments, never a second independent assertion.
            if re.search(r'[;；。!?！?]|(?:但|而且|此外|不过|另称|并已|也已|\b(?:but|however|after|already|and|although)\b)',s,re.I):return False
            if s.count(',')+s.count('，')>0:return False
            cleaned=lhs.sub('甲',rhs.sub('乙',s))
            if re.fullmatch(r'(?:甲(?:只是|受托|这次|是)?(?:替|帮|受)乙(?:代为|来|的|捎个话|捎话|转达|转述|传个话|带话|代答|带个话|报个信|传话|捎信|报信|委托|发言人){1,4}|乙(?:请|让|委托|托)甲(?:替他|替她|代为|帮忙|代|来|帮他|帮她)?(?:通知|告诉|转达|转告|转述|传话|捎话|报个信|带个话|传个话|报信|代答)(?:一声|大家|我|我们)?)',cleaned):continue
            if re.fullmatch(r"(?:甲 (?:is |was )?(?:only )?(?:speaking for|reporting for|on behalf of|acting on behalf of) 乙|乙 asked 甲 to (?:notify|tell|inform|contact|update|speak for|pass (?:the )?message to) (?:us|me|the group|everyone|him|her|them))",cleaned):continue
        return False
    return yes
class AttributionMemory(Memory):
    """Experimental, preview by default. Existing safeguards and reversals are untouched."""
    def _after_assessment(self,q,result,write_when):
        if write_when=='T' and result.get('tag')=='T' and reporter_only(q):
            return dict(result,action='ASK',guard=['different_reported_subject'],question=question(q))
        return result
