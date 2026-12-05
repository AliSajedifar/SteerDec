"""One optional model-authored catalog check; unchanged role-aligned owners."""
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import json, stat, zipfile
from .binding import HERE, raw, sha, require
from . import kfirst35 as base, role_aligned36 as aligned, occupied31 as occupied
from . import paged_evidence as evidence, bounded_evidence as codec

PROFILE='B6_Q25_K_FIRST_CATALOG_CHECK_V1'
PARENT_SHA='900cada36ca3296768935d92899ec060446161f32e65d92ee00d662f02689edb'
INSTRUCTIONS=(HERE/'CATALOG_CHECK38_INSTRUCTIONS.txt').read_bytes().decode('utf-8')
require(sha(INSTRUCTIONS.encode())=='53ec0da22733750f6ac07b1e55e8e111ec3f58e68d67ddaf3f32a7af19d91a51','CATALOG_CHECK_INSTRUCTIONS')
EVIDENCE_KEYS=('inventory','constraints','metrics','limitations','source_policy','lossy_directed_package_overview')

def effective(value):
    return dict(k=value['k'],services=[{k:r[k] for k in ('name','responsibility')} for r in value['services']])

def request(original, draft_literal, view, seed=1730):
    require(original==base.catalog_request(view,seed),'CHECK_ORIGINAL_CATALOG_REQUEST')
    draft=base.parse(draft_literal)
    body=json.loads(original['prompt'].rsplit('\n',1)[1])
    check_body={k:body[k] for k in EVIDENCE_KEYS}
    check_body['provisional_catalog']=draft
    payload=dict(original,prompt=INSTRUCTIONS+'\n'+codec.compact(check_body))
    base.guard_catalog(payload,seed=seed)
    return payload

def decode(value,e,req,received,cell):
    mapped=dict(cell,profile=aligned.PROFILE)
    cat,support=base.decode_catalog(value,e,req,received,mapped,profile=aligned.PROFILE)
    occupied.initial(cat,e)  # Existing legal K/capacity feasibility only.
    support.update(profile=PROFILE,cell=cell)
    return cat,support

def parent(path,subject,e,view):
    """Authenticate the closed pilot parent without exposing final owners to Qwen."""
    require(subject in ('daytrader','sismics-docs','foodfrenzy'),'CHECK_PILOT_SUBJECT')
    data=Path(path).read_bytes();require(len(data)==2153099 and sha(data)==PARENT_SHA,'CHECK_PARENT_ARCHIVE')
    with zipfile.ZipFile(path) as z:
        ns=z.namelist();require(len(ns)==len(set(n.casefold() for n in ns)) and z.testzip() is None,'CHECK_PARENT_ZIP')
        mf=json.loads(z.read('MANIFEST.json'))['files'];require(set(ns)==set(mf)|{'MANIFEST.json'},'CHECK_PARENT_MANIFEST')
        for i in z.infolist():
            p=PurePosixPath(i.filename)
            require(not p.is_absolute() and '..' not in p.parts and ':' not in i.filename and '\\' not in i.filename
                    and not stat.S_ISLNK(i.external_attr>>16),'CHECK_PARENT_PATH')
            if i.filename in mf:
                b=z.read(i.filename);require(mf[i.filename]==dict(bytes=len(b),sha256=sha(b)),'CHECK_PARENT_MEMBER')
        get=lambda n:json.loads(z.read(n))
        cid=subject+'__role_aligned_use1';prefix='cells/'+cid+'/'
        c=next(c for c in map(json.loads,z.read('CALLS.jsonl').splitlines()) if c['cell_id']==cid and c['kind']=='catalog')
        saved=get(c['retained_request']);templates=get('PROMPT_TEMPLATES.json')
        original=dict(saved['request_fields'],system=templates[saved['system_template_sha256']],
                      prompt=templates[saved['prompt_prefix_sha256']]+'\n'+saved['prompt_variable_body'])
        literal=c['literal_model_answer'];value=base.parse(literal);record=get(prefix+'CATALOG.json')
        require(sha(raw(original))==c['request_sha256'] and original==base.catalog_request(view,1730),'CHECK_PARENT_REQUEST')
        require(sha(literal.encode())==c['raw_response_sha256']==record['raw_sha256'],'CHECK_PARENT_RESPONSE')
        projected=base.catalog(dict(services=effective(value)['services']))
        require(record['catalog']==projected and value['k']==len(projected),'CHECK_PARENT_CATALOG')
        require(get('inputs/'+subject+'/EVIDENCE.json')==e,'CHECK_PARENT_INPUT')
        final=occupied.checked_final(get(prefix+'FINAL.json'),e)
        row=next(r for r in get('RESULTS.json')['cells'] if r['cell_id']==cid)
        require(row['delivered'] and row['complete'] and row['binds']==row['evaluations']==1,'CHECK_PARENT_DELIVERY')
        refs={n:mf[prefix+n] for n in ('CATALOG.json','CATALOG_PLAN.json','CATALOG_SUPPORT.json','FINAL.json',
              'delivery/P0.json','delivery/SEAL.json','delivery/evaluation/REQUEST.json','delivery/evaluation/RAW.json','delivery/evaluation/ACCEPTED.json')}
        return dict(draft=dict(original_request=original,literal_answer=literal,catalog_record=record,
                    reference=dict(archive_sha256=PARENT_SHA,cell_id=cid,members=refs)),
                    final=final,row=row,reference=dict(archive_sha256=PARENT_SHA,cell_id=cid,members=refs))

def catalog_check(store,e,view,cell,draft_record,call,usable,accounting,native,saved_draft=False):
    if saved_draft:
        draft=store.get('SAVED_DRAFT.json')
        original,literal=draft['original_request'],draft['literal_answer']
        require(draft['catalog_record']==draft_record,'CHECK_SAVED_DRAFT_RECORD')
    else:
        original=store.get('calls/000/REQUEST.json');literal=store.get('calls/000/RECEIVED.json')['content']
    store.put('draft/CATALOG.json',draft_record,True)
    store.bytes('draft/RAW_RESPONSE.txt',literal.encode(),True)
    req=base.Request(request(original,literal,view,cell['seed']),'catalog',accounting,native,cell['seed'])
    review=dict(status='REVIEW_FAILED_OR_UNKNOWN',effective_changed=False,saved_parent_reused=saved_draft,
                K_draft=base.parse(literal)['k'],K_reviewed=None,check_request_sha256=req.binding,
                draft_response_sha256=sha(literal.encode()),review_calls_allowed=1)
    label='calls/000' if saved_draft else 'calls/001'
    try:
        label,r=call(req,'catalog')
        review['call_label']=label
        if not usable(r,req):
            review['failure']=r['status']
        else:
            value=base.parse(r['content']);cat,support=decode(value,e,req,r,cell)
            changed=effective(value)!=effective(base.parse(literal))
            review.update(status='REVIEW_CHANGED' if changed else 'REVIEW_UNCHANGED_PARENT_REUSED' if saved_draft else 'REVIEW_UNCHANGED',
                effective_changed=changed,saved_parent_reused=saved_draft and not changed,K_reviewed=value['k'],
                explanation_changed=value['boundary_basis']!=base.parse(literal)['boundary_basis'],
                citations_changed=[x['support_type'] for x in value['services']]!=[x['support_type'] for x in base.parse(literal)['services']],
                review_response_sha256=sha(r['content'].encode()),review_received_sha256=sha(raw(r)))
            store.put('review/CATALOG.json',dict(catalog=cat,source_id=r['source_id'],raw_sha256=sha(r['content'].encode())),True)
            store.put('review/VALUE.json',value,True);store.put('review/CATALOG_SUPPORT.json',support,True)
            for n,v in base.catalog_records(support).items():store.put('review/'+n,v,True)
            if changed:draft_record=store.get('review/CATALOG.json')
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        from .practical30 import SharedIntegrity
        from .guard import ModelBlocked
        if isinstance(exc,(SharedIntegrity,ModelBlocked)):raise
        if any(marker in str(exc) for marker in ('MODEL_CHANGED','SOURCE_DRIFT','ENTRYPOINT_DRIFT','DATA_DRIFT',
                'INPUT_BINDING_DRIFT','SAVED_RESPONSE_BINDING','SAVED_REQUEST_CHANGED','SAVED_RAW_CHANGED','RECEIPT_')):
            raise SharedIntegrity(str(exc)) from exc
        review.update(failure=repr(exc),call_label=label)
    store.put('REVIEW.json',review,True)
    return draft_record,review

def authenticate_catalog(store,e,view,cell,accounting,native,required=False):
    """Completed/unknown checks are immutable; resumption never repeats a dispatch."""
    if not store.exists('REVIEW.json'):
        require(not required,'SAVED_CHECK_REVIEW_MISSING');return
    review=store.get('REVIEW.json');saved=store.exists('SAVED_DRAFT.json')
    if saved:
        draft=store.get('SAVED_DRAFT.json');original=draft['original_request'];literal=draft['literal_answer']
    else:
        original=store.get('calls/000/REQUEST.json');literal=store.get('calls/000/RECEIVED.json')['content']
    req=base.Request(request(original,literal,view,cell['seed']),'catalog',accounting,native,cell['seed'])
    require(req.binding==review['check_request_sha256'],'SAVED_CHECK_REQUEST_CHANGED')
    if review['status']=='REVIEW_FAILED_OR_UNKNOWN':return
    from .practical30 import authenticated_return
    r=authenticated_return(store,review['call_label'],req,None,e,cell)
    require(native.accepts(req.grammar,r['content']),'SAVED_CHECK_NATIVE')
    value=base.parse(r['content']);cat,support=decode(value,e,req,r,cell)
    require(store.get('review/VALUE.json')==value and store.get('review/CATALOG_SUPPORT.json')==support,'SAVED_CHECK_CHANGED')
    require(review['effective_changed']==(effective(value)!=effective(base.parse(literal))),'SAVED_CHECK_EQUALITY_CHANGED')
    expected=store.get('review/CATALOG.json') if review['effective_changed'] else store.get('draft/CATALOG.json')
    require(store.get('CATALOG.json')==expected,'SAVED_CHECK_EFFECTIVE_CATALOG_CHANGED')

policy=SimpleNamespace(io=base,ev=SimpleNamespace(catalog_request=base.catalog_request,
    check_page=aligned.check_page,fitted=aligned.fitted,union=evidence.union),
    checked_final=occupied.checked_final,finalize=occupied.finalize,decode_catalog=decode,
    catalog_records=base.catalog_records,catalog_record_prefix='draft/',catalog_check=catalog_check,
    authenticate_catalog=authenticate_catalog)
