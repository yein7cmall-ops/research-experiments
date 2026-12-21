"""When a caller declares separate factual records, distinguish absent documentation from a negative event.
Never infer a positive or negative action from this check. Its only recommendation is to ask.
"""
import re
from .risk import normal,name_match
NO_DATA=re.compile(
    r'(?:至今|目前|暂时|仍然|尚|还)?(?:没(?:有)?|未|无|不再)(?:提供|收到|给出|公布|公开|交来|得到|提交|回复|答复|披露|确认|核实|找到|查到|说明|记录|登记|表态|传来|注明|通知|发布|更新)'
    r'|(?:资料|证明|消息|答复|明细|记录|数据|文件|清单|结果|凭据|名单|报告|信息|情况|统计|详情).{0,8}(?:缺失|空白|找不到|不详|待定|未知|没有|未到|不完整|欠缺|下落不明|没交来|查不到|没找到)'
    r'|(?:暂无|缺少|查不到|找不到|没有|尚无|未见|仍无).{0,6}(?:明细|信息|结果|资料|记录|数字|数据|清单|消息|结论|答复|回复|相关公告|相关通知)'
    r'|\b(?:no|without|lacks?|missing)\s+(?:(?:a|any|current|recent|new|further|reliable|available|public|published|accessible|confirmed|official|final|updated|definitive|recorded|written|up-to-date)\s+){0,4}(?:[a-z-]{2,20}\s+){0,2}(?:records?|reports?|information|details?|updates?|figures?|statistics|evidence|proof|reply|replies|data|decision|response|list|confirmation|status|logs?|documents?|documentation|announcement|notice|answer)\b'
    r"|\b(?:not|hasn't|haven't|didn't|never)\s+(?:yet\s+)?(?:provided|published|reported|disclosed|confirmed|specified|responded|replied|received (?:a |an )?(?:reply|response|notification|decision)|verified|reported|released (?:a |an |the )?(?:report|schedule|list)|announced|given (?:a |an |the )?(?:answer|reply|response))\b"
    r'|\b(?:no word|unable to confirm|remains (?:unconfirmed|unclear|unknown)|still waiting for (?:a|an|the) (?:decision|reply|response|update))\b',
    re.I|re.ASCII)
# Explicit statements about providing a service or actually replying must remain factual negatives.
REPORT_CLAIM=re.compile(r'资料|文件|信息|披露|公布|交了|提交|提供|回复|答复|确认|收到|上报|消息|通知|表态|清单|报告|登记|记录|说明|核实|数据|名单|公开|统计|是否有证据|\b(?:information|figures?|records?|data|paperwork|logs?|reply|replied|report\w*|submit\w*|filing|filed|receiv\w*|recorded|confirmed|respond\w*|publish\w*|answer\w*|disclos\w*|provide\w*|announc\w*|release\w*|document\w*|notifi\w*|paperwork|evidence)\b',re.I|re.ASCII)
AFFIRMATIVE=re.compile(r'(?:但|但是|然而|其实|仍然可以|已经证实|目前已经|不过|更正|刚确认|转而|虽然)|\b(?:but|although|however|instead|correction|despite|nevertheless|yet now)\b',re.I|re.ASCII)
def lacks_support(q):
    who=name_match(normal(q['target']));other=name_match(normal(q['other'])) if q['other'] else None
    h=normal(q['claim'])
    if REPORT_CLAIM.search(h) or (other and other.search(h)):return False
    ss=[normal(x) for x in q['sentences'] if who.search(normal(x))]
    if len(ss)!=1 or (other and other.search(ss[0])) or AFFIRMATIVE.search(ss[0]):return False
    s=who.sub('',ss[0],count=1).strip(' ，,：:.。；;')
    if not s or re.search(r'[。！？!?;；“”"]',s):return False
    # "doesn't provide Wi-Fi" / "未提供接送服务" are negatives, not missing knowledge.
    if re.search(r'(没(?:有)?|未)提供',s) and not re.search(r'结论|决定|余量|名单|数据|信息|明细|记录|证明|资料|消息|数字|文件|统计|报告',s):return False
    if re.search(r"(?:hasn't|not|never) provided\b",s) and not re.search(r'\b(?:data|records?|numbers?|confirmation|information|figures?|reports?|evidence|statistics|details?)\b',s):return False
    return bool(NO_DATA.search(s))
