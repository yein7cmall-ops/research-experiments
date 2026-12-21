"""Conservative single-command English extraction. No data or model access."""
import re


BOUNDARY = re.compile(
    r"""[.!?;\n]+\s*|\s+[—–]\s+|,?\s+(?:and|but|so|instead[,]?)\s+
        (?=(?:(?:please|only|just|now|instead|from\s+now\s+on)\s+)*(?:i\b|my\b|remember\b|keep\b|forget\b|delete\b))
        |,\s*(?=(?:please\b|instead\b|now\b|i\b|my\b|only\b|just\b))""", re.I | re.X)
UNSAFE = re.compile(
    r"""\b(?:forget|erase|remove|delete|discard|stop|ignore|replace|replacing|old|former|formerly|
        previous|previously|used\s+to|was|were|had|before|past|back\s+then|anymore|longer|
        not|never|no|neither|without|except|rather\s+than|instead\s+of|unlike|from\s+.+?\s+to|
        if|whether|might|maybe|perhaps|possibly|probably|could|would|should|or|unsure|
        uncertain|guess|think|considering|planning|plan\s+to|want\s+to|hope\s+to)\b|n['’]t\b""",
    re.I | re.X)
CURRENT = re.compile(
    r"""^(?:(?:now|currently|from\s+now\s+on|these\s+days),?\s+(?:i\b|my\b)|
        i(?:['’]m|\s+am|['’]ve|\s+have)?\s+(?:now|currently|recently|switched\s+to|changed\s+to|moved\s+to)\b|
        my\s+(?:new\s+|current\s+).+?\s+(?:is|are)\b|
        (?:my|i)\s+.{1,70}?\s+(?:now|currently|(?:has\s+)?changed\s+to|switched\s+to)\b)
        .+""", re.I | re.X)
REMEMBER = re.compile(
    r"^(?:(?:please|only|just|now|instead|kindly|from now on)[, ]+)*(?:remember|keep in mind)"
    r"\s+(?:(?:only|just|that)\s+)*(?P<fact>.+)$", re.I)


def sanitize(command):
    explicit, directed = [], []
    for part in BOUNDARY.split(command):
        text = part.strip(" ,:—–-\t")
        if not text or UNSAFE.search(text):
            continue
        match = REMEMBER.fullmatch(text)
        fact = (match["fact"] if match else text).strip(" ,:\"“”")
        fact = re.sub(r"\s+instead$", "", fact, flags=re.I)
        if not fact or re.match(r"^(?:it|this|that|the new one|the latter|the following)\b", fact, re.I):
            continue
        if CURRENT.fullmatch(fact):
            explicit.append(fact)
        elif match:
            directed.append(fact)
    candidates = list(dict.fromkeys(explicit or directed))
    return candidates[0] if len(candidates) == 1 else None
