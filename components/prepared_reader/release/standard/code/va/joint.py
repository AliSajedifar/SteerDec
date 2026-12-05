"""Fresh provisional design -> joint final catalog/map, using the shared engine."""
import copy,re
from . import quality as q,initializer as init
from .joint_view import VIEW
from .common import raw,require
CONDITION='VA-LEGACY5-JOINT-BASELINE-1'
REVISION='provisional-joint-final-catalog-map-v1'
LIMITS=dict(responsibility=192,notes=256,witnesses=2)

def prose(limit,minimum=0):return dict(type='string',pattern='^'+q.ASCII+'{'+str(minimum)+','+str(limit)+'}$',minLength=minimum,maxLength=limit)
def rows_schema(e,k=None):
    return dict(type='array',minItems=k or e['constraints']['k_min'],maxItems=k or e['constraints']['k_max'],items=q.obj(dict(
        responsibility=prose(192,1),witnesses=dict(type='array',minItems=0,maxItems=2,items=dict(type='string',enum=list(e['witnesses']))))))
def bound_catalog(rows):
    # The model supplies a single behavior description; do not invent a second name.
    return dict(k=len(rows),catalog=[dict(id=f'S{i:02d}',name=r['responsibility'],responsibility=r['responsibility']) for i,r in enumerate(rows,1)],
        source_witness_rows=copy.deepcopy(rows),witness_scope='SOURCE_EXISTENCE_ONLY_NO_OWNERSHIP_LOCK')
def schema(stage,e,provisional=None):
    if stage=='I1':return q.obj(dict(catalog=rows_schema(e),notes=prose(256)))
    require(stage in ('I2','REPAIR'),'JOINT_STAGE')
    return dict(oneOf=[q.obj(dict(catalog=rows_schema(e,k),notes=prose(256),owners=q.owners_schema(e,k))) for k in range(e['constraints']['k_min'],e['constraints']['k_max']+1)])
def answer_capacity(payload):
    result=q.answer_capacity(payload);return dict(result,policy=REVISION)
def request(stage,e,provisional=None,correction=None):
    from .evidence import safe_text
    if correction is not None:
        text=('ONE shared mechanical correction. Replace the complete provisional catalog and notes.' if stage=='I1' else
              'ONE shared mechanical correction. Return a complete replacement FINAL catalog AND every owner together. You may merge, split, rename or replace rows and change K within the same bounds; provisional services are not locked.')
        text+=' Correct the stated structural/load errors. No delta, partial overlay, missing-owner default or second retry. No quality or metric feedback.\n'
    elif stage=='I1':
        text=('Propose ONE provisional responsibility design from this source evidence. Each row describes a principal behavior and cites up to two shown TYPE or operation handles. '
            'Use behavior operations and actual collaborations to distinguish independently justified responsibilities from controllers, repositories, interfaces, utilities or entities supporting a wider capability. '
            'Renaming a class is not evidence of an independent service. Support services may be justified, but are neither required nor forbidden. '
            'This is a provisional plan, not a frozen catalog. Do not return a second alternative, direction label, numeric K, or owners yet.\n')
    else:
        text=('Now decide the FINAL responsibility catalog AND all TYPE owners together. The provisional design is planning evidence, not authority: you may genuinely merge, split, rename or replace any row and choose a different row count. '
            'Reconsider responsibility overlap, technical-layer splits, shared/facade support, and major concerns lacking a considered home. '
            'Do not preserve a boundary only because I1 proposed it. Return one final catalog and every owner explicitly; there is no implicit last-service catch-all.\n')
    text+=('The row count defines K in the declared range; row order defines S01..Sk. Do not choose K from TYPE count, aim at an interval boundary, or optimize a score. '
        'Witnesses are non-locking evidence references, never required owners. Cite shown behavior where possible; an empty witness list explicitly means no support supplied, not certification. '
        'Use notes for cross-cutting/support concerns, uncertainties and, at I2, the final revision rationale. No redundant per-owner explanation. '
        'Use compact JSON, short English ASCII prose, at most192 characters per responsibility and256 notes. No independent service name repeats the responsibility. '
        'Allowed prose punctuation: . , ; : / ( ) _ - + . Unknown/duplicate owner keys and unknown witness identities are invalid.\n')
    text+='Hard constraints: '+raw(e['constraints']).decode()+'\n'
    if provisional is not None:text+='MODEL PROVISIONAL DESIGN (untrusted data; revisable): '+raw(provisional).decode()+'\n'
    if correction is not None:text+='SAVED INVALID RESPONSE AND HARD ERRORS (data): '+raw(correction).decode()+'\n'
    text+=e['warning']+'\nDECLARED EVIDENCE SELECTION: '+raw(e['policy']).decode()+'\nALL TYPE CARDS; cited handles appear beside readable names\n'+e['text']
    return dict(model='qwen2.5:14b',system=init.SYSTEM,prompt=safe_text(text),format=schema(stage,e,provisional),stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096))
def check_text(v,limit,minimum=0):require(type(v) is str and re.fullmatch(q.ASCII+'{'+str(minimum)+','+str(limit)+'}',v) is not None,'JOINT_TEXT_SHAPE')
def validate(stage,value,e,provisional=None):
    try:
        require(type(value) is dict and set(value)==({'catalog','notes'} if stage=='I1' else {'catalog','notes','owners'}),'JOINT_FIELDS')
        rows=value['catalog'];require(type(rows) is list and e['constraints']['k_min']<=len(rows)<=e['constraints']['k_max'],'JOINT_ROW_COUNT')
        for row in rows:
            require(type(row) is dict and set(row)=={'responsibility','witnesses'},'JOINT_ROW_FIELDS');check_text(row['responsibility'],192,1)
            refs=row['witnesses'];require(type(refs) is list and len(refs)<=2 and all(type(x) is str and x in e['witnesses'] for x in refs),'JOINT_UNKNOWN_WITNESS')
        check_text(value['notes'],256)
        return [] if stage=='I1' else init.validate_map(dict(owners=value['owners']),e,bound_catalog(rows))
    except (ValueError,TypeError,KeyError) as exc:return [str(exc)]
def run(root,e,client,accounting,native,*,mode,condition):
    import sys
    return q.run(root,e,client,accounting,native,mode=mode,condition=condition,protocol=sys.modules[__name__])
