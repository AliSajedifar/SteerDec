"""Flat displayed-handle language; wire constraints and host admission separated."""
from pathlib import Path
from . import search_profile as sp
from .v3_turbomq import fingerprint, canonical_json
REVISION='six-displayed-handles-host-admission-v2'
STATUS='PASS_NATIVE_WIRE_WITH_HOST_ADMISSION'
OUTPUT=('OUTPUT: Return only {"abstain":true,"focus":[]} or an object with abstain=false and focus=[six displayed T handles]. '
    'Choose exactly six unique known handles directly from the atom table. Do not emit indices, a tree, rationale, operation or destination. '
    'Whole-set exclusions and uniqueness are enforced by the host. Every generation is charged; invalid outputs get no repair or free retry. '
    'The distinct-focus horizon remains ten excluded whole sets. Abstention ends the arm under the existing stop policy; native finalization can commit the protected eligible incumbent and retains the last confirmed state.')
ADMISSION=dict(schema=['JSON object','required abstain/focus','literal modes','exact six array entries for selection','known-handle enum','no extra fields'],
    host=['unique handles','canonical identity before sorting','whole-set exclusions or authenticated exact-context table reuse'],
    forbidden_native_enforcement=False,maximum_excluded_sets=10)

def schema(universe,forbidden=()):
    u=sorted(universe)
    if len(u)<sp.focus_count() or len(set(u))!=len(u) or any(type(v)is not str for v in u):raise ValueError('INVALID_DIRECT_UNIVERSE')
    if len(forbidden)>sp.horizon():raise ValueError('DIRECT_DISTINCT_HORIZON')
    if any(len(b)!=sp.focus_count() or len(set(b))!=sp.focus_count() or not set(b)<=set(u) for b in forbidden):raise ValueError('INVALID_DIRECT_EXCLUSION')
    def obj(abstain,focus):
        return dict(type='object',additionalProperties=False,required=['abstain','focus'],properties=dict(abstain=dict(const=abstain),focus=focus))
    return {'$schema':'http://json-schema.org/draft-07/schema#','anyOf':[
        obj(True,dict(type='array',const=[])), obj(False,dict(type='array',minItems=sp.focus_count(),maxItems=sp.focus_count(),items=dict(type='string',enum=u)))]}

def admit(obj,universe):
    if type(obj)is not dict or set(obj)!={'abstain','focus'} or type(obj['abstain'])is not bool or type(obj['focus'])is not list:raise ValueError('DIRECT_FIELDS')
    ids=obj['focus']
    if any(type(i)is not str for i in ids) or len(set(ids))!=len(ids):raise ValueError('DIRECT_DUPLICATE_OR_TYPE')
    if not set(ids)<=set(universe):raise ValueError('DIRECT_UNKNOWN_HANDLE')
    if (obj['abstain'] and ids) or (not obj['abstain'] and len(ids)!=sp.focus_count()):raise ValueError('DIRECT_MODE_OR_COUNT')
    return ids

class NativeGate:
    def __init__(self,converter,vocabulary,output):
        from .negative_native import runtime_identity
        self.converter=Path(converter);self.vocabulary=vocabulary;self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        from va.request_contract import REVISION as REQUEST_REVISION
        self.identity=dict(runtime_identity(converter,vocabulary),revision=revision(),output_contract_revision=revision(),request_contract_revision=REQUEST_REVISION,
            direct_source_sha256=__import__('hashlib').sha256(Path(__file__).read_bytes()).hexdigest())
        self.profile=sp.binding()
        if self.profile is not None:self.identity['search_profile']=self.profile
        self.capability=dict(revision=revision(),runtime_identity=self.identity,admission=admission())
        self.memory_capability=dict(status=STATUS,revision=revision(),max_sets=sp.horizon(),native_exclusion_claim=False,admission=admission())
        self.cache={}
    def qualify_memory(self):return self.memory_capability
    def check(self,format_,universe,forbidden):
        from .negative_native import compile_schema,NativeGrammar
        sp.require_binding(self.profile)
        if format_!=schema(universe,forbidden):raise ValueError('DIRECT_UNQUALIFIED_FORMAT')
        key=fingerprint(dict(format=format_,forbidden=forbidden,universe=universe,admission=admission()))
        if key in self.cache:return self.cache[key]
        grammar,seconds,identity=compile_schema(self.converter,format_)
        native=NativeGrammar(self.vocabulary,grammar);u=sorted(universe)
        cases=[(dict(abstain=True,focus=[]),True),(dict(abstain=False,focus=u[:sp.focus_count()]),True),
            (dict(abstain=False,focus=[u[0]]*sp.focus_count()),True),(dict(abstain=False,focus=u[:sp.focus_count()-1]),False),
            (dict(abstain=False,focus=u[:sp.focus_count()-1]+['UNKNOWN']),False),(dict(abstain=True,focus=u[:sp.focus_count()]),False)]
        cases.extend((dict(abstain=False,focus=list(b)),True) for b in forbidden)
        try:
            for obj,want in cases:
                for pieces in (False,True):
                    if native.accepts(canonical_json(obj),byte_pieces=pieces)[0]!=want:raise ValueError('DIRECT_NATIVE_WIRE_MISMATCH')
        finally:native.close()
        result=dict(status=STATUS,format_sha256=fingerprint(format_),output_contract_revision=revision(),
            host_admission=admission(),host_admission_identity=fingerprint(admission()),runtime_identity=self.identity,
            excluded_sets_sha256=fingerprint(forbidden),universe_sha256=fingerprint(sorted(universe)),
            native_exclusion_claim=False,converter_seconds=seconds,model_calls=0,**identity)
        (self.output/(key+'.gbnf')).write_bytes(grammar)
        (self.output/(key+'.json')).write_text(canonical_json(result))
        self.cache[key]=result;return result

def revision():return REVISION if sp.current() is None else REVISION+'+'+sp.REVISION
def admission():
    from copy import deepcopy
    value=deepcopy(ADMISSION)
    if sp.current() is not None:
        value['schema']=[sp.words(x) for x in value['schema']]
        value['maximum_excluded_sets']=sp.horizon()
        value['search_profile']=sp.binding()
    return value
def language():
    from types import SimpleNamespace
    return SimpleNamespace(REVISION=revision(),STATUS=STATUS,OUTPUT=sp.words(OUTPUT),ADMISSION=admission(),schema=schema,admit=admit,NativeGate=NativeGate)
