"""Shared suffix DAG plus excluded-prefix trie for canonical unordered six-sets."""
import json
from collections import OrderedDict
from functools import lru_cache
from steerdec.negative_focus import CapabilityError,support
from steerdec.v3_turbomq import fingerprint
from steerdec.weighted_pair_export import sha
REVISION='R2-UF6/GBNF-v1'
MAX_SETS=10

def normalize(universe,forbidden):
    if type(universe) not in (list,tuple) or not all(type(x) is str and x for x in universe) or len(set(universe))!=len(universe) or len(universe)<6:
        raise CapabilityError('INVALID_UF6_UNIVERSE')
    u=sorted(universe);blocks=sorted({support(x,u,6) for x in forbidden})
    if len(blocks)>MAX_SETS:raise CapabilityError('context_memory_exclusion_horizon_exceeded')
    return u,blocks

def grammar(universe,forbidden=()):
    u,blocks=normalize(universe,forbidden);index={v:i for i,v in enumerate(u)};ban=[tuple(index[v] for v in b) for b in blocks]
    rules=OrderedDict();n=len(u)
    def lit(s):return json.dumps(s,ensure_ascii=False)
    # Literal terminal includes exactly the canonical JSON string encoding.
    for i,v in enumerate(u):rules['id'+str(i)]=lit(json.dumps(v,ensure_ascii=False))
    @lru_cache(None)
    def suffix(start,left):
        if n-start<left:return None
        name='s'+str(start)+'x'+str(left)
        tail='' if left==1 else ' ws "," ws '+suffix(start+1,left-1)
        alternatives=['id'+str(start)+tail]
        if n-start>left:alternatives.append(suffix(start+1,left))
        rules[name]=' | '.join(alternatives);return name
    prefixes={}
    def prefix(chosen,active):
        left=6-len(chosen);start=chosen[-1]+1 if chosen else 0
        if not active:return suffix(start,left)
        name='p'+str(len(prefixes));prefixes[chosen]=name;alternatives=[]
        for i in range(start,n-left+1):
            selected=tuple(b for b in active if b[len(chosen)]==i)
            if left==1:
                if not selected:alternatives.append('id'+str(i))
            else:
                child=prefix(chosen+(i,),selected)
                if child:alternatives.append('id'+str(i)+' ws "," ws '+child)
        if not alternatives:return None
        rules[name]=' | '.join(alternatives);return name
    positive=prefix((),tuple(ban))
    abstain=lit('{')+' ws '+lit('"abstain"')+' ws ":" ws "true" ws "," ws '+lit('"focus"')+' ws ":" ws "[" ws "]" ws "}" ws'
    root=abstain
    if positive:
        proposal=lit('{')+' ws '+lit('"abstain"')+' ws ":" ws "false" ws "," ws '+lit('"focus"')+' ws ":" ws "[" ws '+positive+' ws "]" ws "}" ws'
        root+=' | '+proposal
    text='root ::= '+root+'\nws ::= [ \\t\\n\\r]*\n'+'\n'.join(k+' ::= '+v for k,v in rules.items())+'\n'
    body=text.encode('utf-8')
    return body,dict(revision=REVISION,universe_count=n,excluded_distinct_sets=len(blocks),suffix_states=suffix.cache_info().currsize,
        excluded_prefix_states=len(prefixes),rules=len(rules)+2,grammar_bytes=len(body),grammar_sha256=sha(body),
        construction='Shared choose-without-replacement suffix DAG, with only excluded-prefix states specialized; no combination enumeration',
        scope=dict(universe=u,excluded=[list(b) for b in blocks]))

def format_value(universe,forbidden=()):
    body,info=grammar(universe,forbidden)
    return dict(steerdec_format=REVISION,grammar=body.decode(),grammar_sha256=sha(body),scope=info['scope'])

def validate_format(value,universe,forbidden):
    if value!=format_value(universe,forbidden):raise CapabilityError('UF6_EXACT_FORMAT_BINDING')
    return True

def wire_accepts(value,fmt):
    if type(value) is not dict or set(value)!={'abstain','focus'} or type(value['abstain']) is not bool or type(value['focus']) is not list:return False
    f=value['focus']
    if value['abstain']:return f==[]
    u,blocked=normalize(fmt['scope']['universe'],fmt['scope']['excluded'])
    return len(f)==6 and all(type(x) is str and x in u for x in f) and len(set(f))==6 and f==sorted(f) and tuple(f) not in blocked
