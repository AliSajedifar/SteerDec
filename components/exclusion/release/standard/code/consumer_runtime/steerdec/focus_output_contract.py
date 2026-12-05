"""Literal output modes and diagnostics for the owned focus-schema vocabulary."""
import json
from .v3_turbomq import canonical_json
from .v3_shadow import _unique_object
from .v3_focus_public import parse_response

REVISION = 'focus-output-modes-empty-const-native-v1'
OUTPUT = ('OUTPUT: A proposal is one object with "abstain":false and "focus" containing exactly six distinct '
          'in-universe canonical component-ID strings. Abstention is exactly {"abstain":true,"focus":[]}. '
          'Return only that object, with both fields, no extra fields or commentary.')


def empty_focus():
    # The pinned converter recognizes const before its generic-array fallback.
    return {'type':'array','const':[]}


def unmasked_schema(universe):
    return {'$schema':'http://json-schema.org/draft-07/schema#','anyOf':[
        {'type':'object','additionalProperties':False,'required':['abstain','focus'],
         'properties':{'abstain':{'const':True},'focus':empty_focus()}},
        {'type':'object','additionalProperties':False,'required':['abstain','focus'],
         'properties':{'abstain':{'const':False},'focus':{'type':'array','minItems':6,'maxItems':6,
             'items':{'type':'string','enum':list(universe)}}}}]}


def wire_accepts(value, schema):
    """Evaluate only the keywords emitted by our focus builders, not a decoder.

    Unknown schema vocabulary is reported as unmeasurable, never called valid.
    The unchanged scientific parser separately checks distinctness and semantics.
    """
    supported={'$schema','definitions','$ref','type','const','enum','anyOf','required','properties',
               'additionalProperties','minItems','maxItems','items','additionalItems'}
    def check(v,s):
        if set(s)-supported:raise ValueError('Unsupported wire-schema keywords: '+','.join(sorted(set(s)-supported)))
        if '$ref' in s:
            parts=s['$ref'].split('/')
            if len(parts)!=3 or parts[:2]!=['#','definitions']:raise ValueError('Unsupported schema reference')
            return check(v,schema['definitions'][parts[2]])
        if 'type' in s:
            types={'object':dict,'array':list,'string':str,'boolean':bool}
            if s['type'] not in types:raise ValueError('Unsupported schema type')
            if type(v) is not types[s['type']]:return False
        if 'const' in s and (type(v) is not type(s['const']) or v!=s['const']):return False
        if 'enum' in s and all(canonical_json(v)!=canonical_json(x) for x in s['enum']):return False
        if 'anyOf' in s and not any(check(v,x) for x in s['anyOf']):return False
        if type(v) is dict:
            props=s.get('properties',{})
            if set(s.get('required',[]))-set(v):return False
            if s.get('additionalProperties') is False and set(v)-set(props):return False
            if any(not check(v[k],x) for k,x in props.items() if k in v):return False
        if type(v) is list:
            if len(v)<s.get('minItems',0) or len(v)>s.get('maxItems',len(v)):return False
            items=s.get('items')
            if type(items) is list:
                if s.get('additionalItems') is False and len(v)>len(items):return False
                if any(not check(x,t) for x,t in zip(v,items)):return False
            elif type(items) is dict and any(not check(x,items) for x in v):return False
        return True
    return check(value,schema)


def diagnose(raw, public, schema):
    result=dict(revision=REVISION,wire_schema_valid=None,wire_error=None,contradictory_output_mode=False,protocol_error=None)
    try:
        obj=json.loads(raw,object_pairs_hook=_unique_object,
                       parse_constant=lambda value:(_ for _ in ()).throw(ValueError('Nonfinite JSON')))
    except (ValueError,TypeError,RecursionError) as exc:
        result.update(wire_schema_valid=False,wire_error='Invalid JSON: '+str(exc));obj=None
    else:
        result['contradictory_output_mode']=(type(obj) is dict and obj.get('abstain') is True and
                                            type(obj.get('focus')) is list and len(obj['focus'])>0)
        try:result['wire_schema_valid']=wire_accepts(obj,schema)
        except (ValueError,KeyError,TypeError,RecursionError) as exc:result['wire_error']='Unmeasurable schema: '+str(exc)
        if result['wire_schema_valid'] is False:
            result['wire_error']='abstain=true requires focus=[]' if result['contradictory_output_mode'] else 'Response violates the qualified wire schema'
    try:parse_response(raw,public)
    except (ValueError,TypeError,RecursionError) as exc:result['protocol_error']=type(exc).__name__+': '+str(exc)
    return result
