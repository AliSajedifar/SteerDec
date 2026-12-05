"""Strict keyed contracts; ownership conversion is exclusively reversible lookup."""
import re
from copy import deepcopy
from experiments.count_first.contract import raw, decode, sha, identity, require, obj, input_check, PilotConfig, PilotState, state_dict
from experiments.single_map_patch.errors import Errors
from experiments.single_map_patch.contract import validate_assignment as original_assignment
from experiments.joint_plan_v3.evidence import verify

NORMAL_STAGES = ('CATALOG_PLAN','DRAFT_KEYED_ASSIGNMENT','REVIEW_AND_EDIT')
STAGES = tuple(suffix for stage in NORMAL_STAGES for suffix in
    (stage,stage+'_CORRECTION_1',stage+'_CORRECTION_2'))
def base_stage(stage):
    require(stage in STAGES,'V5_STAGE');return stage.split('_CORRECTION_')[0]
MAP_STAGES = tuple(s for s in STAGES if base_stage(s)==NORMAL_STAGES[1])
EDIT_FIELDS = ('drop_empty','merge_into','create','reassign','responsibility_updates')
ALIAS_SUFFIX_MAX = 80
ALIAS_RULE = 'k{stable-card-index:03d}__ + first authoritative simple name; each non-ASCII-alphanumeric-or-underscore becomes underscore; first 80 suffix characters'

def alias(i, card):
    require(bool(card['simple_names']), 'AUTHORITATIVE_SIMPLE_NAME_REQUIRED')
    suffix = re.sub(r'[^A-Za-z0-9_]', '_', card['simple_names'][0])[:ALIAS_SUFFIX_MAX]
    require(bool(suffix), 'NONEMPTY_ALIAS_SUFFIX')
    return f'k{i:03d}__{suffix}'

def index(plan):
    ev = verify(plan)
    pairs = [(alias(i, c), c['key']) for i, c in enumerate(ev['view']['cards'])]
    return dict(aliases=dict(pairs), evidence_identity=ev['identity'],
                identity=identity(dict(evidence=ev['identity'], components=plan['components'], pairs=pairs)))

def text(limit=240):
    return dict(type='string', minLength=1, maxLength=limit)

def array(item, low=1, high=9):
    return dict(type='array', items=item, minItems=low, maxItems=high)

def catalog_schema(plan):
    service=obj(dict(service_id=dict(type='string',pattern='^[a-z][a-z0-9_]{0,23}$'),responsibility=text(320)))
    return obj(dict(services=array(service,3,9),count_tradeoff=text(640),support_treatment=text(640)))

def slots(catalog):
    used={s['service_id'] for s in catalog['response']['services']};out=[]
    for i in range(1,10):
        name=f'new{i:02d}'
        while name in used:name='n'+name
        out.append(name);used.add(name)
    return out

def optional_object(properties):
    return dict(type='object',properties=properties,required=[],additionalProperties=False)

def schema(plan,stage,catalog=None,latest=None):
    stage=base_stage(stage)
    if stage==NORMAL_STAGES[0]:
        return obj(dict(selected_catalog=catalog_schema(plan),rejected_alternatives=array(text(320),0,2)))
    frozen(catalog,plan)
    labels=[s['service_id'] for s in catalog['response']['services']]
    aliases=list(index(plan)['aliases'])
    if stage==NORMAL_STAGES[1]:
        result=obj(dict(assignment=obj({a:dict(type='string',enum=labels) for a in aliases})))
        result['$comment']='V5 catalog binding '+catalog['binding_identity'];return result
    require(type(latest) is dict and latest.get('available') is True,'COMPLETE_BASE_REQUIRED')
    decisions=['ACCEPT','EDIT'] if latest['mechanically_valid'] else ['EDIT']
    target=dict(type='string',enum=labels)
    return obj(dict(decision=dict(type='string',enum=decisions),assessment=text(1000),
        drop_empty=array(target,0,len(labels)),
        merge_into=optional_object({g:target for g in labels}),
        create=optional_object({g:obj(dict(responsibility=text(320),
            members=array(dict(type='string',enum=aliases),1,len(aliases)))) for g in slots(catalog)}),
        reassign=optional_object({a:target for a in aliases}),
        responsibility_updates=optional_object({g:text(320) for g in labels})))


def _check(value, s, path='$'):
    """Bounded exact schema subset, no coercion or unknown-key normalization."""
    if 'oneOf' in s:
        matches=0
        for branch in s['oneOf']:
            try: _check(value, branch, path); matches += 1
            except ValueError: pass
        require(matches == 1, 'SCHEMA_ONE_OF:' + path); return
    typ=s.get('type')
    if typ: require(type(value) is {'object':dict, 'array':list, 'string':str, 'null':type(None), 'integer':int, 'boolean':bool}[typ], 'SCHEMA_TYPE:' + path)
    if 'enum' in s: require(value in s['enum'], 'SCHEMA_ENUM:' + path)
    if typ == 'object':
        require(set(s.get('required', [])) <= set(value), 'SCHEMA_REQUIRED:' + path)
        require(not (set(value)-set(s['properties'])), 'SCHEMA_EXTRA:' + path)
        for k,v in value.items(): _check(v, s['properties'][k], path+'.'+k)
    if typ == 'array':
        require(s.get('minItems',0) <= len(value) <= s.get('maxItems',10000), 'SCHEMA_ARRAY_SIZE:' + path)
        for i,v in enumerate(value): _check(v,s['items'],path+f'[{i}]')
    if typ == 'string':
        require(s.get('minLength',0) <= len(value) <= s.get('maxLength',100000), 'SCHEMA_STRING_SIZE:' + path)
        if s.get('minLength'): require(bool(value.strip()), 'SCHEMA_NONBLANK:' + path)
        if 'pattern' in s: require(re.fullmatch(s['pattern'],value) is not None, 'SCHEMA_PATTERN:' + path)

def check_catalog(value, plan):
    _check(value,catalog_schema(plan))
    ids=[s['service_id'] for s in value['services']]
    require(len(ids)==len(set(ids)), 'DUPLICATE_SERVICE_ID')
    mass=len(plan['configuration']['entity_ids'])
    require(len(ids)<=len(plan['components']) and len(ids)*plan['occupancy']['min']<=mass<=len(ids)*plan['occupancy']['max'], 'NECESSARY_CATALOG_SIZE')

def bind_catalog(value, plan, author_identity):
    check_catalog(value,plan)
    response=dict(services=[{k:s[k] for k in ('service_id','responsibility')} for s in value['services']])
    result=dict(status='VALID_CATALOG',response=response,catalog_identity=identity(response),
                service_count=len(response['services']), authored_catalog=deepcopy(value),
                alias_identity=index(plan)['identity'],plan_identity=identity(plan),author_identity=author_identity)
    result['binding_identity']=identity(result)
    return result

def frozen(catalog, plan):
    require(type(catalog) is dict, 'BOUND_CATALOG_REQUIRED')
    require(catalog==bind_catalog(catalog['authored_catalog'],plan,catalog['author_identity']), 'STALE_CATALOG_BINDING')

def convert(assignment, plan, catalog):
    """No default owner, ordering arithmetic, repair, balancing or selection."""
    _check(dict(assignment=assignment),schema(plan,NORMAL_STAGES[1],catalog))
    aliases=index(plan)['aliases']
    return {aliases[a]:owner for a,owner in assignment.items()}

def reverse(mapping, plan):
    aliases=index(plan)['aliases']; require(set(mapping)==set(aliases.values()), 'REVERSE_COVERAGE')
    return {a:mapping[k] for a,k in aliases.items()}

def apply_edit(value,plan,catalog,latest):
    """Execute only explicit effects on copies; reject the entire final state on any error."""
    frozen(catalog,plan)
    aliases=index(plan)['aliases'];base=latest['derived_assignment']
    require(latest.get('catalog_binding_identity')==catalog['binding_identity'] and
        latest.get('alias_identity')==index(plan)['identity'] and latest.get('map_identity')==identity(base),'STALE_BASE')
    checked=original_assignment(raw(dict(assignment=base)).decode(),plan,catalog)
    require(checked.get('has_unique_complete_base') and checked['mechanically_valid']==latest['mechanically_valid']
        and checked.get('errors',[])==latest.get('errors',[]),'STALE_BASE')
    ids={s['service_id'] for s in catalog['response']['services']}
    drop=value['drop_empty'];merge=value['merge_into'];create=value['create'];moves=value['reassign'];updates=value['responsibility_updates']
    require(len(drop)==len(set(drop)),'CONFLICTING_REMOVAL')
    require(not set(drop)&set(merge),'CONFLICTING_REMOVAL')
    removed=set(drop)|set(merge);retained=ids-removed
    require(set(drop)<=ids and set(merge)<=ids and set(updates)<=ids and
        set(create)<=set(slots(catalog)) and set(moves)<=set(aliases),'UNKNOWN_REFERENCE')
    require(all(t in ids for t in list(merge.values())+list(moves.values())),'UNKNOWN_REFERENCE')
    require(all(t in retained and s!=t for s,t in merge.items()),'MERGE_TARGET_NOT_RETAINED')
    require(all(t in retained for t in moves.values()) and set(updates)<=retained,'TARGET_NOT_RETAINED')
    explicit={};origins={}
    for slot,entry in create.items():
        for a in entry['members']:
            require(a in aliases,'UNKNOWN_REFERENCE')
            require(a not in explicit,'DUPLICATE_EXPLICIT_COMPONENT')
            explicit[a]=slot;origins[a]='create'
    for a,target in moves.items():
        require(a not in explicit,'DUPLICATE_EXPLICIT_COMPONENT')
        explicit[a]=target;origins[a]='reassign'
    if value['decision']=='ACCEPT':
        require(latest['mechanically_valid'],'ACCEPT_OF_INVALID_MAP')
        require(not any(value[f] for f in EDIT_FIELDS),'ACCEPT_WITH_EDITS')
    mapping=deepcopy(base);authority={}
    for a,k in aliases.items():
        if a in explicit:mapping[k]=explicit[a];authority[a]=origins[a]
        elif base[k] in merge:mapping[k]=merge[base[k]];authority[a]='merge_into'
        else:authority[a]='retained_base'
    require(not set(drop)&set(mapping.values()),'NONEMPTY_DELETION')
    authored=deepcopy(catalog['authored_catalog'])
    authored['services']=[dict(service_id=s['service_id'],responsibility=updates.get(s['service_id'],s['responsibility']))
        for s in authored['services'] if s['service_id'] in retained]
    authored['services'] += [dict(service_id=g,responsibility=v['responsibility']) for g,v in create.items()]
    require(3<=len(authored['services'])<=9,'COUNT_BOUNDS')
    changed=[k for k in plan['components'] if base[k]!=mapping[k]]
    require(value['decision']=='ACCEPT' or changed or authored!=catalog['authored_catalog'],'NO_EFFECT')
    author=identity(dict(base_catalog=catalog['binding_identity'],base_map=identity(base),edit=value))
    final_catalog=bind_catalog(authored,plan,author) if authored!=catalog['authored_catalog'] else deepcopy(catalog)
    result=original_assignment(raw(dict(assignment=mapping)).decode(),plan,final_catalog)
    if not result['mechanically_valid']:
        result.update(available=False,derived_assignment={},review_response=value,atomic_published=False)
        return result
    result.update(available=True,derived_assignment=mapping,keyed_response=dict(assignment=reverse(mapping,plan)),
        alias_identity=index(plan)['identity'],catalog_binding_identity=final_catalog['binding_identity'],
        materialized_catalog=final_catalog,review_response=value,review_disposition=value['decision'],
        semantic_support='MODEL_REVIEW_ONLY_NOT_INDEPENDENTLY_CERTIFIED',atomic_published=True,
        initializer_changed_components=len(changed),initializer_changed_entities=sum(len(plan['components'][k]['entity_ids']) for k in changed),
        changed_component_keys=changed,changed_entity_ids=[e for k in changed for e in plan['components'][k]['entity_ids']],
        action_receipt=dict(base_catalog_identity=catalog['binding_identity'],base_map_identity=identity(base),
            final_catalog_identity=final_catalog['binding_identity'],final_map_identity=identity(mapping),
            owner_authority=authority,model_actions={f:value[f] for f in EDIT_FIELDS},host_owner_choices=0))
    return result

def validate(body,plan,stage,catalog=None,latest=None):
    errors=Errors();value=errors.decode(body)
    if errors.items:return errors.result(None,available=False,derived_assignment={},atomic_published=False)
    try:
        kind=base_stage(stage)
        # Exact reference diagnostics precede generic finite-schema diagnostics.
        if kind==NORMAL_STAGES[2] and isinstance(value,dict):
            ids={s['service_id'] for s in catalog['response']['services']};aliases=set(index(plan)['aliases'])
            for field,domain in [('merge_into',ids),('reassign',aliases),('responsibility_updates',ids),('create',set(slots(catalog)))]:
                if isinstance(value.get(field),dict):require(set(value[field])<=domain,'UNKNOWN_REFERENCE')
            for field in ('merge_into','reassign'):
                if isinstance(value.get(field),dict):require(all(isinstance(t,str) and t in ids for t in value[field].values()),'UNKNOWN_REFERENCE')
            if isinstance(value.get('drop_empty'),list):require(all(isinstance(t,str) and t in ids for t in value['drop_empty']),'UNKNOWN_REFERENCE')
            if isinstance(value.get('create'),dict):
                for entry in value['create'].values():
                    if isinstance(entry,dict) and isinstance(entry.get('members'),list):
                        require(all(isinstance(a,str) and a in aliases for a in entry['members']),'UNKNOWN_REFERENCE')
        _check(value,schema(plan,stage,catalog,latest))
        if kind==NORMAL_STAGES[0]:check_catalog(value['selected_catalog'],plan)
        elif kind==NORMAL_STAGES[1]:
            mapping=convert(value['assignment'],plan,catalog)
            result=original_assignment(raw(dict(assignment=mapping)).decode(),plan,catalog)
            result.update(keyed_response=value,derived_assignment=mapping,map_identity=identity(mapping),alias_identity=index(plan)['identity'],
                catalog_binding_identity=catalog['binding_identity'],available=True)
            return result
        else:return apply_edit(value,plan,catalog,latest)
        return dict(status='VALID_ADVISORY',available=True,mechanically_valid=False,response=value,errors=[])
    except (ValueError,KeyError,TypeError) as exc:
        code=str(exc).split(':')[0]
        errors.add(code,'$','Exact atomic stage contract',str(exc))
        return errors.result(value,available=False,derived_assignment={},atomic_published=False)
