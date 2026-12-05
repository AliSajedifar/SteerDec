"""Two bounded downstream stages; exact frozen context, one shared primary correction."""
from json import JSONDecodeError
from experiments.semantic_feasible_hybrid import contract as c
from experiments.semantic_feasible_hybrid.profile import payload,template
from .requests import coverage,txt,en,arr,obj,CapacityBlocked
from .composition_inputs import plans,inputs,ORDER,frozen_cases,verify_frozen
R='SERVICE_ROSTER';H='BOUND_CONCERN_HOMES';STAGES=(R,H)
TASK={
 R:'''Author a roster of 3..9 logical services as services: an array of records with only name and responsibility. Names are unique lowercase ASCII snake-case labels matching ^[a-z][a-z0-9_]{0,31}$; responsibility is substantive text, 1..240 characters. Concerns are activities, data or mechanisms at mixed granularity, not requirements for independent services. Group related concerns under shared accountable responsibilities where supported. A controller, interface, implementation and data type are not automatically separate services. All concerns and support obligations must later be accounted for. Source and technical relationships are evidence, not automatic co-location rules. Do not use metrics to pick names or S. Do not return per-concern homes, IDs, membership lists or reason paragraphs.''',
 H:'''Return concern_homes: exactly every frozen registry ID as a required key, each value one exact name from BOUND SERVICE ROSTER. Actually group related concerns by reusing the same name. No new names, repeated roster, IDs, S, status or membership tables. At least three distinct names must be used. Unused roster proposals remain recorded and are not active services. All concerns remain accounted for, even without supporting primary atoms. Used capabilities do not create owner alternatives; frozen tags do not change. Optional policy_reasons is a sparse object keyed only by unresolved obligations. A nonempty candidate-specific reason explicitly adopts that obligation's mapped destination as policy; without it preferences remain empty. Policy is not source-derived ownership proof.'''}

def schema(plan,stage,tx):
    c.require(stage in STAGES,'BOUNDED_STAGE')
    if stage==R:
        service=c.obj(dict(name=dict(type='string',pattern='^[a-z][a-z0-9_]{0,31}$'),responsibility=txt(240,1)))
        return c.obj(dict(services=arr(service,9,3)))
    frozen_roster(tx['roster'],tx['case'])
    names=[x['name'] for x in tx['roster']['response']['services']]
    fields=dict(concern_homes=c.obj({x['id']:en(names) for x in tx['case']['registry']}),
        policy_reasons=obj({x['id']:txt(240,1) for x in tx['case']['registry'] if x['status']=='UNRESOLVED'}))
    return obj(fields,('concern_homes',))

def bind_roster(value,body,case):
    result=dict(response=value,raw_sha256=c.sha(body.encode()),case_identity=c.identity(case),claim_status='MODEL_ROSTER_NOT_SEMANTICALLY_VALIDATED')
    result['identity']=c.identity(result);return result

def frozen_roster(roster,case):
    c.require(roster['identity']==c.identity({k:v for k,v in roster.items() if k!='identity'}) and roster['case_identity']==c.identity(case),'ROSTER_BINDING')
    c._check(roster['response'],schema(None,R,{}))
    names=[s['name'] for s in roster['response']['services']]
    c.require(len(names)==len(set(names)),'DUPLICATE_ROSTER_NAME')

def validate(body,plan,stage,tx):
    value=None
    try:
        c.require(isinstance(body,str) and len(body.encode())<=131072,'RESPONSE_BYTE_LIMIT')
        value=c.decode(body)
        if stage==R and isinstance(value,dict) and isinstance(value.get('services'),list):
            c.require(3<=len(value['services'])<=9,f'ROSTER_COUNT:actual={len(value["services"])} min=3 max=9')
        if stage==H and isinstance(value,dict) and isinstance(value.get('concern_homes'),dict):
            actual=set(value['concern_homes']);expected={x['id'] for x in tx['case']['registry']}
            c.require(actual==expected,'OBLIGATION_KEYS:expected='+str(len(expected))+' actual='+str(len(actual))+' missing='+str(sorted(expected-actual))+' extra='+str(sorted(actual-expected)))
        c._check(value,schema(plan,stage,tx))
        result=dict(status='VALID',response=value,raw_sha256=c.sha(body.encode()),semantic_assessment='NOT_RUN')
        if stage==R:
            names=[s['name'] for s in value['services']]
            c.require(len(names)==len(set(names)),'DUPLICATE_ROSTER_NAME')
            result['roster']=bind_roster(value,body,tx['case'])
        else:
            result['coverage']=coverage(tx['case']['registry'],value)
            result['unused_proposals']=[s for s in tx['roster']['response']['services'] if s['name'] not in result['coverage']['active']]
        return result
    except (ValueError,TypeError,KeyError) as exc:
        error=str(exc)
        eligible=isinstance(exc,JSONDecodeError) or error.startswith(('DUPLICATE_JSON_KEY','DUPLICATE_ROSTER_NAME','ROSTER_COUNT','ACTIVE_COUNT','OBLIGATION_KEYS','POLICY_'))
        if error.startswith('SCHEMA_'):
            # No correction for unrelated optional prose or extra annotations.
            eligible=(not error.startswith('SCHEMA_EXTRA:') and
                (not isinstance(value,dict) or stage==R and ('services' not in value or '.services' in error) or
                 stage==H and ('concern_homes' not in value or '.concern_homes' in error or '.policy_reasons' in error)))
        return dict(status='INVALID_CONTRACT',error=error,correction_eligible=bool(eligible))

def request(plan,stage,tx,selected=()):
    f=tx['case'];parts=[f['policy_text'],TASK[stage],f['frozen_model_context']]
    if stage==H:
        frozen_roster(tx['roster'],f)
        parts.append('BOUND SERVICE ROSTER (model claims; names are the exact allowed vocabulary) '+c.raw(tx['roster']['response']).decode())
    if tx.get('correction'):
        parts.append('ONE SHARED MECHANICAL PRIMARY-CONTRACT CORRECTION. You may change the erroneous primary roster or grouping choices to fix the concrete error. Preserve source identities, every concern key, whole-atom accounting and all frozen tags; do not preserve invalid values merely because they were unambiguous. No upstream regeneration or semantic retry. Exact prior reply and error: '+c.raw(tx['correction']).decode())
    req=payload(f['system'],'\n'.join(parts),tx['schema'],c.CATALOG)
    c.require(req['options']==f['provider_options'],'EXACT_FROZEN_OPTIONS')
    return req

def fit_request(plan,stage,tx,gate):
    req=request(plan,stage,tx);f=tx['case']
    receipt=dict(selected_ids=[],visible_fact_ids=sorted({x for v in f['atom_metadata'].values() for x in v['visible_fact_ids']}),
        case_identity=c.identity(f),context_sha256=c.sha(f['frozen_model_context'].encode()),
        projection_identity=f['source_projection_identity'],runtime_omissions=[])
    try:receipt['native_input']=gate.measure(req)
    except ValueError as exc:
        if str(exc) not in ('INPUT_TOKEN_CAPACITY','INPUT_BYTE_CAPACITY'):raise
        receipt['native_input']=dict(input_tokens=len(gate.vocab.encode(template(req))),input_limit=req['options']['num_ctx']-req['options']['num_predict'],error=str(exc))
        raise CapacityBlocked(req,receipt) from exc
    return req,receipt
