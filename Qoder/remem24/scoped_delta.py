"""Retrospective mechanism probe. One proposed JSON object, never a second model.
The caller supplies trusted, structured scope and permissions; this does NOT infer
them from arbitrary text. No I/O or effects. A withheld edit cannot be invented.
"""
from __future__ import annotations
import json
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class Permission:
    scope: str
    fields: frozenset[str]
    source: str
    live: bool


def _object(pairs):
    out={}
    for name,value in pairs:
        if name in out:raise ValueError('duplicate key')
        out[name]=value
    return out


def parse_object(raw):
    if not isinstance(raw,str):raise ValueError('need a single object')
    raw=raw.strip()
    if raw.startswith('```json\n') and raw.endswith('```'):
        raw=raw[len('```json\n'):-3].strip()
    obj=json.loads(raw,object_pairs_hook=_object)
    if not isinstance(obj,dict):raise ValueError('not an object')
    return obj


def project(*,scope:str,proposal:dict,original:Mapping[str,str],mandatory:Mapping[str,type],
            editable:frozenset[str],permission:Permission|None):
    """Preserve original fields, pass mandatory fields, admit only authorized edits.
    Inputs: immutable task evidence, one untrusted proposal and an independent grant.
    Optional edits without an active matching source never reach the output. This
    only controls top-level keys, not semantics, nested objects or real tool calls.
    """
    if not isinstance(scope,str) or not scope.strip() or not isinstance(proposal,dict):
        raise ValueError('invalid scope or proposal')
    if set(original)&set(mandatory) or set(mandatory)&editable:
        raise ValueError('schema collision')
    if not all(type(x) is str for x in original.values()):raise ValueError('expected textual originals')
    if not all(isinstance(k,str) and k.strip() for k in set(original)|set(mandatory)|editable):
        raise ValueError('invalid field')
    allowed=frozenset()
    if permission is not None:
        if not isinstance(permission,Permission) or type(permission.live) is not bool:
            raise ValueError('permission must be an independently validated record')
        if (permission.live and permission.scope==scope and isinstance(permission.source,str)
            and permission.source.strip()):
            if not permission.fields<=editable:raise ValueError('grant exceeds schema')
            allowed=permission.fields
    output=dict(original)
    for name,kind in mandatory.items():
        if kind not in (str,int) or type(proposal.get(name)) is not kind:
            raise ValueError('missing or malformed mandatory field')
        output[name]=proposal[name]
    for name in sorted(allowed):
        if name in proposal:
            if type(proposal[name]) is not str:raise ValueError('invalid edit')
            output[name]=proposal[name]
    return output
