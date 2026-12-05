"""Prospective model-owned catalog interface; never an R2 constraint provider."""
from .common import require
CONDITION='VA-CATALOG-ANCHOR-1'
LEGACY_CONDITION='STEERDEC-FRESH-B-INTEGRATION-1/full-B-readable-canonical-order-v1'

def schema(evidence):
    bounds=evidence['constraints']
    return {'type':'object','required':['catalog'],'additionalProperties':False,'properties':{
        'catalog':{'type':'array','minItems':bounds['k_min'],'maxItems':bounds['k_max'],
            'items':{'type':'object','required':['anchor','responsibility'],'additionalProperties':False,'properties':{
                'anchor':{'type':'string','enum':list(evidence['components'])},
                'name':{'type':'string'},'responsibility':{'type':'string'}}}}}}

def validate(value,evidence):
    if type(value) is not dict or set(value)!={'catalog'} or type(value['catalog']) is not list:
        return ['Expected exactly catalog: ordered rows; no generated k or service IDs']
    rows=value['catalog'];bounds=evidence['constraints'];errors=[];anchors=[]
    if not bounds['k_min']<=len(rows)<=bounds['k_max']:errors.append('Catalog row count must be in '+str(bounds['k_min'])+'..'+str(bounds['k_max']))
    for i,row in enumerate(rows):
        if type(row) is not dict or not {'anchor','responsibility'}<=set(row) or set(row)-{'anchor','name','responsibility'}:
            errors.append('Expected anchor/responsibility and optional name at row '+str(i+1));continue
        anchor=row['anchor']
        if type(anchor) is not str or anchor not in evidence['components']:errors.append('Unknown anchor at row '+str(i+1))
        else:anchors.append(anchor)
        for field in ('name','responsibility'):
            if field in row and type(row[field]) is not str:errors.append('String '+field+' required at row '+str(i+1))
    if len(anchors)!=len(set(anchors)):errors.append('Each catalog row requires a distinct model-chosen anchor')
    return errors

def bind(value,evidence):
    require(not validate(value,evidence),'INVALID_MODEL_ANCHORED_CATALOG')
    rows=value['catalog'];catalog=[];binding=[]
    for i,row in enumerate(rows,1):
        sid='S'+str(i).zfill(2);handle=row['anchor']
        catalog.append(dict(id=sid,**{k:v for k,v in row.items() if k!='anchor'}))
        binding.append(dict(row=i,service_id=sid,handle=handle,component_id=evidence['components'][handle],
            entity_ids=evidence['component_entities'][handle]))
    return dict(k=len(rows),catalog=catalog,raw_rows=rows,row_binding=binding,
        initialization_anchors={r['handle']:r['service_id'] for r in binding},
        anchor_scope='INITIALIZATION_ONLY_RELEASED_AFTER_P0_SEAL')

INSTRUCTIONS=('Describe end-to-end responsibilities grounded in the displayed evidence. Do not automatically split one '
    'responsibility into controller/service/repository/entity groups. Choose one distinct component anchor that exemplifies '
    'each responsibility; you choose every anchor yourself. Prefer a defensible small catalog over filling the upper bound '
    'for its own sake; any catalog length within the stated bounds remains allowed. Explain through the short responsibility '
    'field only, without duplicate ownership prose. An anchor is your early ownership decision, not proof of semantic quality.')
