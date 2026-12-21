"""Pure, label-free source policies with immutable request/utterance pair scores."""
import math
import unicodedata
from lexical_control import _COMMAND, _END, rank

POLICIES=("lexical","cross_raw","cross_focus","focus_gate","hybrid","hybrid_cap")
BASELINES=("bm25_3","bge_3","rrf_3")


def focus(request):
    text=unicodedata.normalize("NFKC",request).replace("’","'")
    match=_COMMAND.search(text)
    if match is None:
        return text
    clause=_END.split(text[match.end():],1)[0].strip(" ,.!?")
    return clause if clause else text


def choose(name,request,records,raw,focused):
    if name not in POLICIES:
        raise ValueError(name)
    if not records:
        return []
    if not all(i in raw and i in focused and math.isfinite(raw[i]) and
               math.isfinite(focused[i]) for i in records):
        raise ValueError("Missing or non-finite pair score")
    if name=="lexical":
        return rank(request,records)
    if name=="cross_raw":
        scores=raw
    elif name in ("cross_focus","focus_gate"):
        scores=focused
    else:
        scores={i:max(raw[i],focused[i]) for i in records}
    order=sorted(records,key=lambda i:(-scores[i],i))
    if name in ("cross_raw","cross_focus"):
        return order[:3]
    if name!="hybrid_cap":
        minimum=max(0.,scores[order[0]]-4.)
        order=[i for i in order if scores[i]>=minimum]
    if name=="focus_gate":
        return order[:3]
    lexical=rank(request,records)
    return (lexical+[i for i in order if i not in lexical])[:3]


def decisions(turns,requests,pairs):
    if sorted(set(requests)) != requests or len(pairs)!=len(requests):
        raise ValueError("Malformed request sequence")
    deleted={name:set() for name in POLICIES}
    plans={name:[] for name in POLICIES}
    for pos,p in zip(requests,pairs,strict=True):
        ids=[j for j in range(pos) if j not in requests]
        if pos!=p["position"] or ids!=p["ids"]:
            raise ValueError("Incomplete request prefix")
        scores=[dict(zip(ids,p[k],strict=True)) for k in ("raw","focus")]
        for name in POLICIES:
            live={i:turns[i] for i in ids if i not in deleted[name]}
            removed=choose(name,turns[pos],live,*scores)
            if not set(removed)<=live.keys() or len(removed)!=len(set(removed)) or len(removed)>3:
                raise ValueError("Invalid deletion plan")
            plans[name].append(dict(position=pos,removed=removed))
            deleted[name].update(removed)
    return plans
