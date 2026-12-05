"""Inherited single 14B/L4 runtime, explicit stage-local output reserve change."""
from copy import deepcopy
from experiments.catalog_bound_keyed_v5.profile import PROFILE as INHERITED, ROOT
from .contract import CATALOG, PREFERENCES, SELECT, require, identity

PROFILE = dict(id='hyb-sf1-single14b-l4', inherited=INHERITED,
    stages={CATALOG:dict(num_predict=8192, input_tokens=24576),
            PREFERENCES:dict(num_predict=8192, input_tokens=24576),
            SELECT:dict(num_predict=4096, input_tokens=28672)},
    correction='Same stage budget, one shared correction per project', input_bytes=131072,
    authority='HOST_FROM_MODEL_PREFERENCES', independent_semantic_review='NOT_RUN', r2_authority=False)

def payload(system, prompt, schema, stage):
    options=dict(INHERITED['options'], num_predict=PROFILE['stages'][stage]['num_predict'])
    return dict(model=INHERITED['model'], system=system, prompt=prompt, format=schema,
        stream=False, truncate=False, shift=False, keep_alive='30m', options=options)

def template(req):
    options=req['options']
    require(options.get('num_predict') in (4096,8192), 'HYB_OUTPUT_RESERVE')
    require({k:v for k,v in options.items() if k!='num_predict'} ==
            {k:v for k,v in INHERITED['options'].items() if k!='num_predict'}, 'EXACT_INHERITED_OPTIONS')
    require(req == dict(model=INHERITED['model'], system=req['system'], prompt=req['prompt'],
        format=req['format'], stream=False, truncate=False, shift=False, keep_alive='30m',options=options), 'EXACT_HYB_REQUEST')
    t=INHERITED['template']
    return t['prefix']+req['system']+t['between']+req['prompt']+t['suffix']
