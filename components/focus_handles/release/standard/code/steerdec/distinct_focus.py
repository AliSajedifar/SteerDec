"""Prospective wire contract: a canonical increasing chain of six selected IDs.

Suffix DAG: O(6*N + 6*N*blocked_sets), never enumerates six-subsets. Choosing an
ID narrows the suffix to strictly greater IDs. Only exact blocked paths vanish.
"""
import json
from pathlib import Path
from .v3_turbomq import canonical_json,fingerprint
REVISION='six-distinct-increasing-chain-v1'
OUTPUT=('OUTPUT: Return only an object with abstain and focus. Abstention is '
        '{"abstain":true,"focus":[]}. Otherwise abstain is false and focus is a chain of '
        'exactly six distinct known component IDs in ascending canonical string order: '
        'each node has "id" and "next"; the sixth has only "id". Choose the entire set '
        'yourself; ordering only serializes it. No extra fields. The native format defines the chain.')

def encode(ids):
    node=None
    for item in reversed(sorted(ids)):
        node={'id':item} if node is None else {'id':item,'next':node}
    return node

def decode(node):
    ids=[]
    for i in range(6):
        required={'id'} if i==5 else {'id','next'}
        if type(node) is not dict or set(node)!=required or type(node['id']) is not str:
            raise ValueError('Invalid six-node focus chain')
        ids.append(node['id']);node=node.get('next')
    if ids!=sorted(ids) or len(set(ids))!=6:raise ValueError('Focus IDs must be six distinct increasing strings')
    return ids

def schema(universe,forbidden=()):
    u=sorted(universe)
    if len(u)<6 or len(set(u))!=len(u) or any(type(x) is not str for x in u):raise ValueError('Invalid universe')
    blocks=sorted({tuple(sorted(b)) for b in forbidden})
    if len(blocks)>10 or any(len(b)!=6 or len(set(b))!=6 or not set(b)<=set(u) for b in blocks):raise ValueError('Invalid whole-set exclusions')
    definitions={};memo={}
    # Explicit DFS frames preserve the old recursive visit/name order and suffix
    # DAG bytes without an N-deep Python call stack. The set domain is unchanged.
    root=(0,6,tuple(blocks));stack=[(root,0)]
    frames={}
    def push(key):
        if len(u)-key[0]>=key[1] and key not in memo:stack.append((key,0))
    while stack:
        key,phase=stack.pop();i,left,blocked=key
        if phase==0:
            if key in memo:continue
            name='s'+str(len(memo));memo[key]={'$ref':'#/definitions/'+name}
            matching=tuple(b[1:] for b in blocked if b[0]==u[i])
            tail=(i+1,left-1,matching);skip=(i+1,left,tuple(b for b in blocked if b[0]!=u[i]))
            frames[key]=(name,matching,tail,skip,[])
            stack.append((key,1))
            if left>1:push(tail)
        elif phase==1:
            name,matching,tail,skip,choices=frames[key]
            if left==1:
                if not matching:choices.append({'type':'object','properties':{'id':{'const':u[i]}},'required':['id'],'additionalProperties':False})
            elif memo.get(tail) is not None:choices.append({'type':'object','properties':{'id':{'const':u[i]},'next':memo[tail]},'required':['id','next'],'additionalProperties':False})
            stack.append((key,2));push(skip)
        else:
            name,matching,tail,skip,choices=frames.pop(key)
            if memo.get(skip) is not None:choices.append(memo[skip])
            if not choices:memo[key]=None
            else:definitions[name]=choices[0] if len(choices)==1 else {'anyOf':choices}
    choice=memo[root]
    modes=[{'type':'object','properties':{'abstain':{'const':True},'focus':{'type':'array','const':[]}},'required':['abstain','focus'],'additionalProperties':False}]
    if choice is not None:modes.append({'type':'object','properties':{'abstain':{'const':False},'focus':choice},'required':['abstain','focus'],'additionalProperties':False})
    return {'$schema':'http://json-schema.org/draft-07/schema#','definitions':definitions,'anyOf':modes}

class NativeGate:
    def __init__(self,converter,vocabulary,output):
        from .negative_native import runtime_identity
        self.converter=Path(converter);self.vocabulary=vocabulary;self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.identity={**runtime_identity(converter,vocabulary),'distinct_generator_sha256':__import__('hashlib').sha256(Path(__file__).read_bytes()).hexdigest(),'revision':REVISION}
        self.cache={};self.capability={'revision':REVISION,'runtime_identity':self.identity};self.memory_capability=None
        self.qualify_memory()
    def qualify_memory(self):
        if self.memory_capability is None:
            u=list('ABCDEFGHIJKLMNOP');blocks=[list('ABCDE')+[x] for x in u[5:15]]
            receipts=[self.check(schema(u,blocks[:n]),u,blocks[:n]) for n in (0,1,10)]
            self.memory_capability=dict(status='PASS',max_sets=10,revision=REVISION,runtime_identity=self.identity,formats=[r['format_sha256'] for r in receipts])
        return self.memory_capability
    def check(self,format_,universe,forbidden):
        from .negative_native import compile_schema,NativeGrammar
        if format_!=schema(universe,forbidden):raise ValueError('UNQUALIFIED_DISTINCT_FOCUS_FORMAT')
        key=fingerprint(format_)
        if key in self.cache:return self.cache[key]
        grammar,seconds,identity=compile_schema(self.converter,format_)
        native=NativeGrammar(self.vocabulary,grammar);u=sorted(universe);blocked={tuple(sorted(b)) for b in forbidden}
        cases=[(dict(abstain=True,focus=[]),True),(dict(abstain=True,focus=encode(u[:6])),False),
               (dict(abstain=False,focus=u[:6]),False)]
        legal=None
        # At most ten forbidden sets: eleven adjacent windows or one-member
        # changes suffice for a representative; no large subset enumeration.
        candidates=[u[i:i+6] for i in range(len(u)-5)]+[u[:5]+[x] for x in u[5:]]
        legal=next((s for s in candidates if tuple(s) not in blocked),None)
        if legal:cases.append((dict(abstain=False,focus=encode(legal)),True))
        for block in blocked:
            cases.append((dict(abstain=False,focus=encode(block)),False))
            alt=next((sorted([x for x in block if x!=old]+[new]) for old in block for new in u if new not in block and tuple(sorted([x for x in block if x!=old]+[new])) not in blocked),None)
            if alt:cases.append((dict(abstain=False,focus=encode(alt)),True))
        try:
            for obj,expected in cases:
                for pieces in (False,True):
                    if native.accepts(canonical_json(obj),byte_pieces=pieces)[0]!=expected:raise ValueError('DISTINCT_NATIVE_ACCEPTANCE_MISMATCH')
        finally:native.close()
        target=self.output/key;target.mkdir(exist_ok=True);(target/'compiled.gbnf').write_bytes(grammar)
        result=dict(status='PASS',format_sha256=key,output_contract_revision=REVISION,**identity,
                    schema_bytes=len(canonical_json(format_).encode()),converter_seconds=seconds,excluded_distinct_sets=len(blocked),
                    grammar_member=key+'/compiled.gbnf',runtime_identity=self.identity,capability_identity=fingerprint(self.capability),
                    canonical_increasing_chain=True,model_calls=0)
        (target/'receipt.json').write_text(canonical_json(result),encoding='utf-8');self.cache[key]=result;return result
