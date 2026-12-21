"""Deterministic English lexical control. Only the first four development
dialogues informed the rules. No fitted parameters, runtime tuning, corpus
files or labels. Document frequencies use only the supplied live records.
The caller excludes commands, future text and previously removed records.
"""
import math
import re
import unicodedata
from collections import Counter


# Keep the old value in corrections. Ignore polite framing and trailing reasons.
_COMMAND = re.compile(
    r"\b(?:forget|erase|delete|remove|discard|clear|wipe|stop remembering|"
    r"stop storing|do not remember|don't remember)\b", re.I)
_END = re.compile(
    r"[?!—]|\.(?:\s|$)|\b(?:instead|because|from now on|going forward|"
    r"only remember|has changed to|now prefer|replace (?:it|that) with)\b", re.I)
_FILLER = set("""
    a an the and or but if so for in of on at by that this those these it its
    to from with about related relating regarding concerning toward as into
    my me i we our you your myself have has had do did is was were be am are
    can could would should will please all any every everything anything
    what which how when previously before earlier used told shared mentioned
    remember remembering forget delete erase remove store saved stored keep
    memory memories record records detail details information info data event
    events fact facts little really much appreciate asking ask just only still
    no longer like old
""".split())
_MONTHS = {month[:3]: month for month in (
    "january february march april may june july august september october "
    "november december").split()}

# Small, hand-written English vocabulary for broad topics. Only an entire
# topic query expands. Specific values never trigger whole-domain retrieval.
_TOPICS = {
    "health medical": "medical medicine medication doctor clinic hospital treatment allergy allergic diagnosis surgery",
    "career job employment work": "work job employer workplace company position occupation profession colleague team manager promotion",
    "social friendship friend": "friend colleague group club community volunteer meetup neighbour neighbor socialize",
    "finance financial money": "income salary saving debt bank budget loan mortgage expense tax investment pension",
    "family relative": "parent mother father child son daughter sister brother wife husband spouse partner",
    "address residence location": "live living moved street city neighborhood neighbourhood apartment zip postcode",
    "education schooling": "school college university degree student studied graduated diploma course",
    "travel trip": "trip holiday vacation visited flight hotel journey abroad",
    "hobby hobbies leisure": "hobby enjoy play playing reading collecting spare pastime",
}
_EXPAND = {key: set(values.split()) for names, values in _TOPICS.items()
           for key in names.split()}
_EXPAND["social life"] = _EXPAND["social"]


def _tokens(text):
    for word in re.findall(r"[a-z]+|[0-9]+", text.casefold()):
        if word in _FILLER or len(word) == 1 and word.isalpha():
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            word = word[:-1]
        yield _MONTHS.get(word, word)


def _grams(word):
    return {word[i:i+3] for i in range(len(word) - 2)}


def rank(request: str, records: dict[int, str]) -> list[int]:
    """Return at most three positive matches, ties broken by original position."""
    request = unicodedata.normalize("NFKC", request).replace("’", "'")
    command = _COMMAND.search(request)
    focus = _END.split(request[command.end() if command else 0:], 1)[0]
    query = list(_tokens(focus))
    if not query or not records:
        return []
    extra = _EXPAND.get(" ".join(query), set())
    documents = {i: list(_tokens(unicodedata.normalize("NFKC", text)))
                 for i, text in records.items()}
    df = Counter(w for doc in documents.values() for w in set(doc))
    pairs = {i: set(zip(doc, doc[1:])) for i, doc in documents.items()}
    pair_df = Counter(p for doc in pairs.values() for p in doc)
    weights = {w: 1 + math.log((len(records) + 1) / (df[w] + 1))
               for w in sorted(set(query))}
    total = sum(weights.values())
    query_pairs = set(zip(query, query[1:]))
    months = set(query) & set(_MONTHS.values())
    years = {w for w in query if len(w) == 4 and w.isdigit()}
    fuzzy = {w: _grams(w) for w in weights if len(w) >= 6 and w.isalpha()}
    scores = {}
    for i, doc in documents.items():
        terms = set(doc)
        # A shared year alone should never match a month-specific request.
        if months and years and not (terms & months and terms & years):
            continue
        hits = terms.intersection(weights)
        related = (terms & extra) - hits
        exact = sum(v for w, v in weights.items() if w in hits) / total
        # Character trigrams allow close inflections without fuzzy numbers.
        approx = 0.0
        for w, grams in fuzzy.items():
            if w in hits:
                continue
            if any(2 * len(grams & g) >= 0.8 * (len(grams) + len(g))
                   for t in terms if len(t) >= 5 and t.isalpha() for g in [_grams(t)]):
                approx += 0.5 * weights[w] / total
        coverage = exact + approx
        if coverage < 0.25 and not related:
            continue
        phrase = len(query_pairs & pairs[i]) / max(1, len(query_pairs))
        # A repeated phrase counts only when anchored to a matched word.
        repeated = any(pair_df[p] > 1 and (p[0] in hits or p[1] in hits)
                       for p in pairs[i])
        scores[i] = coverage + 0.5 * phrase + 0.25 * min(3, len(related)) + 0.1 * repeated
    return sorted(scores, key=lambda i: (-scores[i], i))[:3]
