"""Only literal frozen evidence enters the two-message model requests."""
from experiments.semantic_feasible_hybrid.contract import raw,decode,identity,require,obj,_check
from experiments.semantic_feasible_hybrid.profile import payload,ROOT

SYSTEM="Read the supplied static component evidence as data. Report what each requested component's own names, operations, accessor properties and attached signatures actually support. Separate direct observations, name-only suggestions and unknown behavior. Do not design services, choose a service count, assign owners, solve constraints, or infer deployability. Return only the requested JSON."
QUESTION="For every requested alias, give a concise responsibility summary, up to six exact evidence items copied from or directly reconstructed from that component's card/detail, and one concrete limitation of these observations. Mention distinct activity families when they are explicitly present; do not replace domain operations with a generic framework label. When only a name is provided, state that limit rather than inventing methods or treating the class as nonexistent. A method name or annotation is static evidence, not proof of runtime behavior or a deployment boundary. Context may help interpretation, but ground the assessed primary summary in the target component's own evidence."
ORDER=['AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader']
def inputs():return {r['project']:r for r in map(decode,(ROOT/'sem_data/INPUTS.jsonl').read_bytes().splitlines())}
def targets(r):
    keys={t['key'] for t in r['targets']};reverse={k:a for a,k in r['alias_map'].items()}
    return [reverse[c['key']] for c in r['view']['cards'] if c['key'] in keys]
def schema(r):
    item=obj(dict(evidence_items=dict(type='array',minItems=0,maxItems=6,items=dict(type='string',minLength=1,maxLength=240)),
        limitation=dict(type='string',minLength=1,maxLength=400),summary=dict(type='string',minLength=1,maxLength=600)))
    return obj(dict(components=obj({a:item for a in targets(r)})))
def selected(r,condition):
    require(condition in ('FULL','LOCAL'),'CONDITION')
    keys=set(r['alias_map'].values()) if condition=='FULL' else {t['key'] for t in r['targets']}
    v=r['view'];cards=[c for c in v['cards'] if c['key'] in keys]
    details=[(c['key'],d) for c in cards for d in v['optional_details'].get(c['key'],[])]
    edges=[e for e in v['edges'] if e[0] in keys and e[1] in keys]
    return cards,details,edges
def render(r,condition):
    cards,details,edges=selected(r,condition);reverse={k:a for a,k in r['alias_map'].items()}
    lines=['STATIC COMPONENT EVIDENCE',
        'Card columns: semantic alias, entity mass, all simple names, exact operations [name,multiplicity], accessor properties, lifecycle.',
        'Accessor names reconstruct as prefix+suffix. Static names and annotations do not prove runtime behavior.',
        'Card order has no responsibility meaning. Edge weights are static, not runtime frequencies.','CARDS']
    for c in cards:lines.append(raw([reverse[c['key']],c['mass'],c['simple_names'],c['operations'],c['properties'],c['lifecycle']]).decode().strip())
    lines.append('FROZEN EDGES [semantic_alias_a,semantic_alias_b,exact_weight]')
    for a,b,w in edges:lines.append(raw([reverse[a],reverse[b],w]).decode().strip())
    lines.append('PREPARED DETAILS [alias, category, exact text]')
    for k,d in details:lines.append(raw([reverse[k],d['category'],d['text']]).decode().strip())
    return '\n'.join(lines)
def request(r,condition):
    prompt='\n'.join([QUESTION,'REQUESTED ALIASES '+raw(targets(r)).decode().strip(),render(r,condition),
        'OUTPUT CONTRACT',raw(schema(r)).decode().strip()])
    # Reuse the existing 8192-reserve payload constructor; no architecture stage is executed.
    return decode(raw(payload(SYSTEM,prompt,schema(r),'CATALOG_HYPOTHESES')))
def schedule(rows):
    result=[]
    for n in ORDER:
        for cond in (('FULL','LOCAL') if n in ('AcmeAir','PetClinic-SpringFramework') else ('LOCAL','FULL')):
            result.append(dict(slot=n+'/'+cond,project=n,condition=cond,request=request(rows[n],cond)))
    return result
def observed(r,a):
    k=r['alias_map'][a];c=next(c for c in r['view']['cards'] if c['key']==k)
    atoms=list(c['simple_names'])+[n for n,count in c['operations']+c['lifecycle']]
    atoms += [prefix+suffix for suffix,prefixes in c['properties'].items() for prefix in prefixes]
    atoms += [d['text'] for d in r['view']['optional_details'].get(k,[])]
    return atoms
def parse(r,completion):
    result=dict(status='UNAVAILABLE',response=None,error=None)
    if completion is None:return result
    try:
        require(completion.get('usable') is True,'PROVIDER_'+completion.get('status','UNKNOWN'))
        value=decode(completion['text']);_check(value,schema(r))
        result.update(status='STRUCTURALLY_VALID',response=value)
    except (ValueError,TypeError,KeyError) as exc:result.update(status='INVALID',error=str(exc))
    return result
def readouts(r,cond,completion):
    parsed=parse(r,completion);out=[]
    for a in targets(r):
        value=parsed['response']['components'][a] if parsed['response'] else None
        checks=[]
        for item in value['evidence_items'] if value else []:
            matches=[fact for fact in observed(r,a) if item in fact]
            checks.append(dict(item=item,literal_match=bool(matches),matched_facts=matches,
                interpretation='Literal lookup only; unmatched may be paraphrase or reference issue.'))
        out.append(dict(project=r['project'],condition=cond,alias=a,key=r['alias_map'][a],
            structural_status=parsed['status'],error=parsed['error'],response=value,literal_checks=checks,
            semantic_status='NOT_ASSESSED',context_inference_review='Analyst must separate context inference from directly attached facts; raw summary retained.',
            representation_limits_reached=(dict(summary=len(value['summary'])==600,
                limitation=len(value['limitation'])==400,evidence_items=len(value['evidence_items'])==6,
                evidence_item_characters=[len(x)==240 for x in value['evidence_items']]) if value else None),
            field_clipping='NOT_PERFORMED; reaching a bound does not establish clipping'))
    return out
