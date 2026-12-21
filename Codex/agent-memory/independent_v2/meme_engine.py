"""Local MEME mechanism experiment. The inference API accepts only text, never annotations."""
from collections import deque
from dataclasses import dataclass, field
import ast
import hashlib
import json
from pathlib import Path
import re


PINS={
    "meme_data_generate_gold_facts.py":"d94403c378ee5dc78794e00041140ebce292a08a3dfc08feb842569f562dbdca",
    "meme_data_generate_episode.py":"26eba5bc570ca207c4d98979d8c395d9db8ea9967ee83c735d4ebfaf24e6c50f",
    "meme_data_dependency_maps_dependency_map_personallife.json":
        "b95051dd5b36e84477be35d9f45f17c4f1c33d833bfc2eb2b2f4d91c32050551",
    "meme_data_dependency_maps_dependency_map_software.json":
        "9d42848b8242ba957f7e868496c11f95bc18197cdbce58c6e057464c199e0fe1"
}
ARMS=("frozen","direct","one_hop","closure","rebuild")
UNKNOWN=("unobserved","")
INVALID=("uncertain","")
REMOVED=("deleted","")


def load_schema(root):
    # Extract only the public, unfilled grammar constants. Never import or execute downloaded code.
    wanted={"FACT_TEMPLATES","DEPENDENCY_TEMPLATES","CHANGE_TEMPLATES","SOURCE_PHRASES",
            "IF_THEN_TEMPLATES","DELETE_PATTERNS","DELETE_ENTITY_MAP","QUESTION_TEMPLATES"}
    schema={}
    for name,expected in PINS.items():
        raw=(Path(root)/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError("MEME grammar hash mismatch: "+name)
        if name.endswith(".py"):
            for node in ast.parse(raw.decode()).body:
                if (isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                        and node.targets[0].id in wanted):
                    schema[node.targets[0].id]=ast.literal_eval(node.value)
        else:
            d="personal_life" if "personallife" in name else "software_project"
            schema[d]=[(e["source"],e["target"],e["pattern"]) for e in json.loads(raw)["edges"]]
    if wanted-set(schema):
        raise ValueError("Unavailable grammar")
    return schema


def norm(text):
    return " ".join(text.casefold().split())


def compile_form(template):
    out=re.escape(template)
    for name in ("value","before","after","after_value","source_value"):
        out=out.replace(re.escape("{"+name+"}"),"(?P<"+name+">.+?)")
    return re.compile(out,re.I|re.S)


def clean(text):
    # Strip the conversation wrapper, preserving punctuation and line breaks in quoted values.
    text=text.strip()
    for tail in (". Do you have any thoughts on that?",". Any tips or things to watch out for?"):
        if text.endswith(tail):
            return text[:-len(tail)]
    return text.removesuffix(".")


def natural_sentence(text):
    """Normalize common wording in ordinary declarations. Do not rewrite quoted ER text."""
    if "word for word:" in text:
        return text
    text=re.split(r"(?<=[.!?])\s+",text,1)[0].rstrip(".").replace("’","'")
    replacements=(
        (r"^The team's lead is ","Our team lead is "),
        (r"^The team's ","Our "),
        (r"^The team uses ","We use "),
        (r"^The team is using ","We're using "),
        (r" as their (framework|database)$",r" as our \1"),
        (r"^Our (?:team )?meeting is ","Team meeting is "),
        (r"^The team meeting is ","Team meeting is "),
        (r"^(?:The |Our )(monitoring dashboard|changelog|project docs|staging) ",r"\1 "),
        (r"^Our (?:team )?(?:Slack )?channel is ","Our team channel is "),
        (r"^My sleep usually ","I usually sleep "),
        (r"^I'm currently (learning|subscribed to|studying at) ",r"I'm \1 "),
        (r"^I'm planning a big purchase — an? ","I'm planning a big purchase — "),
        (r" is (?:set at|set to|currently) "," is "),
        (r" in the repo root$"," in repo root"),
        (r"(?<=\w) on ((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days)$",r" \1"),
        (r"((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day) at (\d+) ?(am|pm)$",r"\1 \2\3"),
    )
    for pattern,replacement in replacements:
        text=re.sub(pattern,replacement,text,flags=re.I)
    return text


@dataclass(frozen=True)
class Event:
    kind:str
    key:str
    value:str
    parent:str=""


class Grammar:
    def __init__(self,schema,domain):
        def get(key):
            return schema[key][domain]
        self.queries={norm(q):k for k,q in get("QUESTION_TEMPLATES").items()}
        self.facts=[]
        self.deps=[]
        self.changes=[]
        self.removals=[]
        self.future=[]
        templates=get("FACT_TEMPLATES")
        for key,form in sorted(templates.items(),key=lambda kv:-len(kv[1])):
            self.facts.append((key,compile_form(form)))
        for key,form in get("CHANGE_TEMPLATES").items():
            self.changes.append((key,compile_form(form)))
        future=dict(get("IF_THEN_TEMPLATES"))
        for src,dst,pattern in schema[domain]:
            future.setdefault((src,dst),"If my "+src.replace("_"," ")+" changes, my "+
                              dst.replace("_"," ")+" will be {after_value}")
            if pattern not in get("DEPENDENCY_TEMPLATES"):
                continue
            form=get("DEPENDENCY_TEMPLATES")[pattern]
            phrase=get("SOURCE_PHRASES").get(src,"{value}").replace("{value}","{source_value}")
            template=form.replace("{target_fact}",templates[dst]).replace("{source_entity_phrase}",phrase)
            self.deps.append((src,dst,compile_form(template)))
        for (src,dst),form in future.items():
            self.future.append((src,dst,compile_form(form)))
        for key in get("QUESTION_TEMPLATES"):
            pat=get("DELETE_ENTITY_MAP").get(key,"my_is")
            name,verb=pat if isinstance(pat,tuple) else (pat,"")
            tpl=schema["DELETE_PATTERNS"][name].rstrip(".")
            form=tpl.replace("{entity_name}",key.replace("_"," ")).replace("{verb}",verb)
            self.removals.append((key,compile_form(form)))

    def parse(self,text,state):
        text=clean(text)
        if "Please " in text and ("that from your memory" in text or "Please forget that" in text):
            options=[]
            for key,pattern in self.removals:
                m=pattern.fullmatch(text)
                if m:
                    prev=state.get(key,UNKNOWN)
                    options.append((prev[0]=="known" and norm(prev[1])==norm(m["value"]),key))
            if len(options)>1:
                options=[x for x in options if x[0]]
            if len(options)==1:
                return Event("remove",options[0][1],"")
            return None
        if text.startswith("If "):
            for src,dst,pattern in self.future:
                m=pattern.fullmatch(text)
                if m:
                    return Event("promise",dst,m["after_value"],src)
            return None
        for key,pattern in self.changes:
            m=pattern.fullmatch(text)
            if m:
                return Event("change",key,m["after"])
        if " — " in text:
            options=[]
            for src,dst,pattern in self.deps:
                m=pattern.fullmatch(text)
                if m:
                    previous=state.get(src,UNKNOWN)
                    value=m.groupdict().get("source_value")
                    matched=previous[0]=="known" and value and norm(previous[1])==norm(value)
                    options.append((bool(matched),Event("dependent",dst,m["value"],src)))
            if options:
                return max(options,key=lambda x:x[0])[1]
        # Natural conversational turns often continue after an initial factual sentence.
        sentence=natural_sentence(text)
        for key,pattern in self.facts:
            m=pattern.fullmatch(sentence)
            if m:
                return Event("state",key,m["value"])
        return None

    def ask(self,state,text):
        return state.get(self.queries.get(norm(text)),UNKNOWN)


@dataclass
class Memory:
    values:dict=field(default_factory=dict)
    parents:dict=field(default_factory=dict)
    promises:dict=field(default_factory=dict)

    def write(self,ev):
        if ev.kind=="promise":
            self.promises[ev.parent,ev.key]=ev.value
            self.parents[ev.key]=ev.parent
        else:
            self.values[ev.key]=REMOVED if ev.kind=="remove" else ("known",ev.value)
            if ev.kind=="dependent":
                self.parents[ev.key]=ev.parent
            elif ev.kind in ("change","remove"):
                self.parents.pop(ev.key,None)

    def copy(self):
        return Memory(self.values.copy(),self.parents.copy(),self.promises.copy())


def incremental(store,events,depth):
    """Forward work-list propagation over the previously parsed state."""
    result=store.copy()
    visits=0
    for ev in events:
        result.write(ev)
        if ev.kind not in ("change","remove"):
            continue
        children={}
        for child,parent in result.parents.items():
            children.setdefault(parent,[]).append(child)
        todo=deque([(ev.key,0)])
        visited=set()
        while todo:
            src,hop=todo.popleft()
            if src in visited:
                raise ValueError("Only acyclic explicit single-parent dependencies are supported")
            visited.add(src)
            if depth is not None and hop>=depth:
                continue
            for dst in children.get(src,()):
                value=result.promises.get((src,dst)) if result.values[src][0]=="known" else None
                result.values[dst]=("known",value) if value else INVALID
                visits+=1
                todo.append((dst,hop+1))
    return result,visits


def rebuild(grammar,prior,later):
    """Reparse all raw speech. After each edit, walk backwards from every potential dependent."""
    state=Memory()
    examined=0
    for index,text in enumerate(prior+later):
        event=grammar.parse(text,state.values)
        if event is None:
            continue
        state.write(event)
        if index<len(prior) or event.kind not in ("change","remove"):
            continue
        changes={}
        for child in state.parents:
            examined+=1
            cur=child
            path=[]
            while cur in state.parents:
                if cur in path:
                    raise ValueError("Cyclic dependency")
                path.append(cur)
                cur=state.parents[cur]
                if cur==event.key:
                    break
            if cur!=event.key:
                continue
            value=state.values[cur]
            for dst in reversed(path):
                if value[0]=="known" and (cur,dst) in state.promises:
                    value=("known",state.promises[cur,dst])
                else:
                    value=INVALID
                cur=dst
            changes[child]=value
        state.values.update(changes)
    return state,examined


def predict(grammar,prior,later,before_questions,after_questions):
    """Return predictions from user text only. Each episode has one pre/post boundary."""
    before=Memory()
    for raw in prior:
        ev=grammar.parse(raw,before.values)
        if ev:
            before.write(ev)
    pre=[grammar.ask(before.values,q) for q in before_questions]
    events=[]
    for raw in later:
        ev=grammar.parse(raw,before.values)
        if ev:
            events.append(ev)
    one,c1=incremental(before,events,1)
    direct,_=incremental(before,events,0)
    closure,c2=incremental(before,events,None)
    rebuilt,cr=rebuild(grammar,prior,later)
    states=dict(frozen=before,direct=direct,one_hop=one,closure=closure,rebuild=rebuilt)
    counts=dict(pre_turns=len(prior),post_turns=len(later),pre_states=len(before.values),
                declared_edges=len(before.parents),promises=len(before.promises),
                explicit_edits=sum(e.kind in ("change","remove") for e in events),
                direct_changes=sum(e.kind=="change" for e in events),deletions=sum(e.kind=="remove" for e in events),
                one_hop_visits=c1,closure_visits=c2,rebuild_candidates=cr,equal=closure==rebuilt)
    outputs={method:[grammar.ask(state.values,q) for q in after_questions] for method,state in states.items()}
    return pre,outputs,counts
