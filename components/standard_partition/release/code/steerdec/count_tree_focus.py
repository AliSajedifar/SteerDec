"""Six-element count tree with finite whole-tree exclusions, shared by shape.

Exactly one wire tree per subset. A blocked pair (left,right) excludes only
that pair: equal left branches keep every other right; other lefts keep all
rights. No union ban and no host choice or repair.
"""
import json
from pathlib import Path
from .v3_turbomq import canonical_json,fingerprint
REVISION='six-distinct-count-tree-v2'
OUTPUT=('OUTPUT '+REVISION+': only {abstain,focus}. Abstention is {"abstain":true,"focus":[]}. Otherwise focus is {"selection":TREE}. '
    'The root covers ALL known component handles in ascending canonical string order, with selected count 6. '
    'For a range of n handles and selected count d: d=0 is null; d=n is true (select every handle in that range); '
    'otherwise split at floor(n/2) and return [j,left,right], choosing j selections in the first half and d-j in the rest. '
    'Recurse by the same rules. You choose all six members; positions serialize identities, never responsibilities. '
    'The native language excludes only the complete forbidden sets. No extra fields.')

def encode(ids,universe):
    u=sorted(universe);chosen=set(ids)
    if len(ids)!=6 or len(chosen)!=6 or not chosen<=set(u):raise ValueError('SIX_DISTINCT_KNOWN_REQUIRED')
    def walk(values):
        d=sum(x in chosen for x in values);n=len(values)
        if not d:return None
        if d==n:return True
        a=n//2;return [sum(x in chosen for x in values[:a]),walk(values[:a]),walk(values[a:])]
    return {'selection':walk(u)}

def decode(node,universe):
    if type(node) is not dict or set(node)!={'selection'}:raise ValueError('COUNT_TREE_FIELDS')
    u=sorted(universe);ids=[]
    def walk(tree,start,n,d):
        if d==0:
            if tree is not None:raise ValueError('COUNT_TREE_ZERO')
        elif d==n:
            if tree is not True:raise ValueError('COUNT_TREE_FULL')
            ids.extend(u[start:start+n])
        else:
            a=n//2;b=n-a
            if type(tree) is not list or len(tree)!=3 or type(tree[0]) is not int or not max(0,d-b)<=tree[0]<=min(d,a):raise ValueError('COUNT_TREE_COUNT')
            walk(tree[1],start,a,tree[0]);walk(tree[2],start+a,b,d-tree[0])
    walk(node['selection'],0,len(u),6)
    if len(ids)!=6 or len(set(ids))!=6:raise ValueError('COUNT_TREE_CARDINALITY')
    return ids

def schema(universe,forbidden=()):
    u=sorted(universe);blocks=sorted({tuple(sorted(b)) for b in forbidden})
    if len(u)<6 or len(set(u))!=len(u) or any(type(x) is not str for x in u):raise ValueError('FOCUS_UNIVERSE')
    if len(blocks)>10 or any(len(b)!=6 or len(set(b))!=6 or not set(b)<=set(u) for b in blocks):raise ValueError('WHOLE_SET_EXCLUSIONS')
    definitions={};memo={}
    def key(t):return canonical_json(t)
    def exact(t):
        if t is None:return {'type':'null'}
        if t is True:return {'const':True}
        return {'type':'array','items':[{'const':t[0]},exact(t[1]),exact(t[2])],'minItems':3,'maxItems':3}
    def tuple3(j,l,r):return {'type':'array','items':[{'const':j},l,r],'minItems':3,'maxItems':3}
    def ref(n,d,excluded=()):
        ex=tuple(sorted(set(key(t) for t in excluded)));mk=(n,d,ex)
        if mk in memo:return memo[mk]
        name='c'+str(len(memo));memo[mk]={'$ref':'#/definitions/'+name}
        if d==0 or d==n:
            value=None if ex else exact(None if d==0 else True)
        else:
            a=n//2;b=n-a;byj={};choices=[]
            for text in ex:
                t=json.loads(text);byj.setdefault(t[0],[]).append(t)
            for j in range(max(0,d-b),min(d,a)+1):
                pairs=byj.get(j,[]);lefts={key(t[1]):t[1] for t in pairs}
                other=ref(a,j,list(lefts.values()));right=ref(b,d-j)
                if other is not None and right is not None:choices.append(tuple3(j,other,right))
                for lk,left in sorted(lefts.items()):
                    rest=ref(b,d-j,[t[2] for t in pairs if key(t[1])==lk])
                    if rest is not None:choices.append(tuple3(j,exact(left),rest))
            value=choices[0] if len(choices)==1 else {'anyOf':choices} if choices else None
        if value is None:memo[mk]=None
        else:definitions[name]=value
        return memo[mk]
    choice=ref(len(u),6,[encode(b,u)['selection'] for b in blocks])
    modes=[{'type':'object','properties':{'abstain':{'const':True},'focus':{'type':'array','const':[]}},'required':['abstain','focus'],'additionalProperties':False}]
    if choice is not None:modes.append({'type':'object','properties':{'abstain':{'const':False},'focus':{'type':'object','properties':{'selection':choice},'required':['selection'],'additionalProperties':False}},'required':['abstain','focus'],'additionalProperties':False})
    return {'$schema':'http://json-schema.org/draft-07/schema#','definitions':definitions,'anyOf':modes}

class NativeGate:
    def __init__(self,converter,vocabulary,output):
        from .negative_native import runtime_identity
        self.converter=Path(converter);self.vocabulary=vocabulary;self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.identity={**runtime_identity(converter,vocabulary),'count_tree_sha256':__import__('hashlib').sha256(Path(__file__).read_bytes()).hexdigest(),'revision':REVISION,'output_contract_revision':REVISION}
        self.cache={};self.capability={'revision':REVISION,'runtime_identity':self.identity};self.memory_capability=None;self.qualify_memory()
    def qualify_memory(self):
        if self.memory_capability is None:
            u=list('ABCDEFGHIJKLMNOP');b=[list('ABCDE')+[x] for x in u[5:15]]
            self.memory_capability=dict(status='PASS',max_sets=10,revision=REVISION,runtime_identity=self.identity,formats=[self.check(schema(u,b[:n]),u,b[:n])['format_sha256'] for n in (0,1,10)])
        return self.memory_capability
    def check(self,format_,universe,forbidden):
        from .negative_native import compile_schema,NativeGrammar
        if format_!=schema(universe,forbidden):raise ValueError('UNQUALIFIED_COUNT_TREE_FOCUS_FORMAT')
        k=fingerprint(format_)
        if k in self.cache:return self.cache[k]
        grammar,seconds,identity=compile_schema(self.converter,format_);native=NativeGrammar(self.vocabulary,grammar)
        u=sorted(universe);blocked={tuple(sorted(b)) for b in forbidden}
        cases=[(dict(abstain=True,focus=[]),True),(dict(abstain=True,focus=encode(u[:6],u)),False),(dict(abstain=False,focus=[]),False)]
        candidates=[u[i:i+6] for i in range(len(u)-5)]+[u[:5]+[x] for x in u[5:]]
        for vals in [next((v for v in candidates if tuple(v) not in blocked),None),*map(list,blocked)]:
            if vals:cases.append((dict(abstain=False,focus=encode(vals,u)),tuple(vals) not in blocked))
        for block in blocked:
            alt=next((sorted([x for x in block if x!=old]+[new]) for old in block for new in u if new not in block and tuple(sorted([x for x in block if x!=old]+[new])) not in blocked),None)
            if alt:cases.append((dict(abstain=False,focus=encode(alt,u)),True))
        try:
            for obj,expected in cases:
                for pieces in (False,True):
                    if native.accepts(canonical_json(obj),byte_pieces=pieces)[0]!=expected:raise ValueError('COUNT_TREE_NATIVE_MISMATCH')
        finally:native.close()
        p=self.output/k;p.mkdir(exist_ok=True);(p/'compiled.gbnf').write_bytes(grammar)
        r=dict(status='PASS',format_sha256=k,output_contract_revision=REVISION,**identity,schema_bytes=len(canonical_json(format_).encode()),converter_seconds=seconds,
            excluded_distinct_sets=len(blocked),grammar_member=k+'/compiled.gbnf',runtime_identity=self.identity,capability_identity=fingerprint(self.capability),model_calls=0)
        (p/'receipt.json').write_text(canonical_json(r),encoding='utf8');self.cache[k]=r;return r
