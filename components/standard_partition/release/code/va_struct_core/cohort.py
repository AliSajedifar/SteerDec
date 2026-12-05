"""Authenticated cohort extension and post-selection saved-map diagnostics.

Construction remains runner.run -> core.build. No alternate scientific pipeline.
"""
import copy
import datetime
import json
import time
import zipfile
from pathlib import Path
from va.common import read, raw, sha, require
from va.receiver import selected
from va import external_eval
from . import CONDITION, core
from .storage import load, publish, host_validate, retained
from .checks import independent
from .runner import MAINTAINED, REPO, closure, file_id, identity, journal, protected_files

EXTENSION='VA-B6-STRUCT-CORE-1/LEGACY5-UNCHANGED-METHOD-EXTENSION-1'
ORDER=('jpetstore','plants','spring-petclinic','daytrader','acemair')
ROLES={'REPORT.md','METHOD.json','CANDIDATES.jsonl','METRICS.csv','CHECKS.jsonl','PATCH.diff'}


def parent_records(archive):
    with zipfile.ZipFile(archive) as z:
        require(len(z.namelist())==6 and set(z.namelist())==ROLES,'PARENT_SIX_ROLES')
        files={n:z.read(n) for n in z.namelist()}
    return files,[json.loads(x) for x in files['CANDIDATES.jsonl'].splitlines()]


def authenticate_parent(root,archive):
    root=Path(root);archive=Path(archive);files,rows=parent_records(archive)
    for name,body in files.items():require((root/'delivery'/name).read_bytes()==body,'PARENT_LOCAL_PAYLOAD:'+name)
    method=json.loads(files['METHOD.json']);checks=[json.loads(x) for x in files['CHECKS.jsonl'].splitlines()]
    amendment=next(r for r in checks if r.get('kind')=='INTEGRATION_DEFECT_CORRECTION')
    for name,h in method['source_closure'].items():
        if name.endswith('/runner.py'):continue
        require(sha((MAINTAINED/name).read_bytes())==h,'UNCHANGED_SCIENTIFIC_CLOSURE:'+name)
    require(sha((MAINTAINED/'source/va_k12/selector.py').read_bytes())==method['selectors']['secondary_sha256'],'UNCHANGED_DIAGNOSTIC_SELECTOR')
    require(external_eval.code_closure()==method['evaluation']['evaluator_closure'],'UNCHANGED_EVALUATOR')
    result=read(root/'RESULT.json')
    require(result['method_sha256']==sha(files['METHOD.json']),'PARENT_METHOD')
    builds=[r for r in rows if r['record_type']=='HIERARCHY_BUILD']
    require(len(builds)==45 and len([r for r in rows if r['record_type']=='PRIMARY_VALIDATED_CUT'])==30,'PARENT_COUNTS')
    for r in builds:
        p=root/'builds'/(r['label']+'.json');require(sha(p.read_bytes())==r['sha256'],'PARENT_BANK_BYTES')
        bank=read(p);require(all(bank[k]==r[k] for k in bank),'PARENT_BANK_RECORD')
    for r in rows:
        if r['record_type']=='PRIMARY_VALIDATED_CUT':
            p0,seal=retained(root/'candidates'/f"{r['subject']}-K{r['K']:02d}")
            require(p0==r['P0'] and read(root/'candidates'/f"{r['subject']}-K{r['K']:02d}"/'SEAL.json')==r['seal'],'PARENT_CUT')
        if r['record_type']=='PRIMARY_SELECTION':
            require(retained(root/'selected'/r['subject'])[0]==r['consumer_compatible_P0'],'PARENT_SELECTED_BYTES')
        if r['record_type']=='SOURCE_REVIEW':require(read(root/'SOURCE_REVIEW.json')[r['subject']]==r['issues'],'PARENT_SOURCE_REVIEW')
    return dict(root=str(root.resolve()),archive=str(archive.resolve()),archive_identity=file_id(archive),
                payloads={n:dict(bytes=len(b),sha256=sha(b)) for n,b in files.items()},
                inherited_method_utf8=files['METHOD.json'].decode(),method_sha256=sha(files['METHOD.json']),
                original_source_closure=method['source_closure'],accepted_runner_amendment=amendment,
                subjects=[s['subject'] for s in result['subjects']],builds=45,primary_cuts=30,
                record_line_sha256=[sha(line) for line in files['CANDIDATES.jsonl'].splitlines(keepends=True)],
                primary_metrics_utf8=files['METRICS.csv'].decode(),
                source_assessments='Exact selected state and source spans revalidated by report; no rewritten inherited records')


def bind_reference(root,name,data):
    refpath=MAINTAINED/'legacy5_references'/(name+'.json')
    child=REPO/'_va_legacy5_work/references'/(name+'.zip')
    cachepath=REPO/'_va_legacy5_work/reference-evaluations'/(name+'.json')
    ref=read(refpath);cache=read(cachepath)
    require(sha(child.read_bytes())==ref['parent_sha256'] and cache['reference']==ref,'REFERENCE_PARENT_AND_CACHE')
    from va.report import archive_members
    files,audit=archive_members(child)
    records=[json.loads(x) for x in files['STATES.jsonl'].splitlines()]
    p0=next(x['record'] for x in records if x['record_type']=='SEALED_NATIVE_MODEL_P0')
    require(audit['accepted_P0'] and p0['validated_state']==ref['state'],'PREDETERMINED_MODEL_P0_NOT_ENDPOINT')
    require(ref['descriptor_sha256']==sha(Path(data['descriptor']).read_bytes()),'REFERENCE_FULL_B_DESCRIPTOR')
    require(cache['evidence']==data['ev'],'EXACT_CACHED_EVIDENCE')
    e=cache['result'];b=e['binding'];state=ref['state']
    require(b['evidence_id']==data['ev']['evidence_id'] and b['code_closure']==external_eval.code_closure() and
            b['raw_membership_sha256']==sha(raw(state['assignments'])) and b['state_id']==state['state_id'] and
            b['parent']==ref['parent_sha256'] and b['condition']==ref['condition'],'EXACT_EVALUATION_BINDING')
    packet=dict(subject=name,scope='PREDETERMINED_SAVED_MODEL_P0_COMPARISON_ONLY',descriptor_sha256=ref['descriptor_sha256'],
                evidence_id=data['ev']['evidence_id'],code_closure=external_eval.code_closure(),records=[dict(
                label=name+'-COMPLETED-FULL-B-MODEL-P0',condition=ref['condition'],state=state,evaluation=e,
                P0_record_hash=p0['record_hash'],parent_sha256=ref['parent_sha256'],provenance=ref['parent_provenance'],
                scope='ARCHIVED_P0_NOT_ENDPOINT',cache_binding=dict(path=str(cachepath),**file_id(cachepath)),
                historical_counts=ref['parent_provenance'])])
    path=root/'references'/(name+'.json');publish(path,packet)
    return dict(path=str(path.resolve()),**file_id(path),cached_evaluation_reused=True,new_evaluator_invocations=0,
                source_files={str(p.resolve()):file_id(p) for p in (refpath,child,cachepath)},
                P0_record_hash=p0['record_hash'],evaluation_id=e['evaluation_id'])


def freeze(root,index,task,subjects,reuse_root,reuse_archive):
    root=Path(root);task=Path(task);require(not root.exists(),'FRESH_ROOT_REQUIRED')
    require(subjects and len(subjects)==len(set(subjects)) and set(subjects)<=set(ORDER),'EXPLICIT_LEGACY_COHORT_REQUIRED')
    require(reuse_root and reuse_archive,'AUTHENTICATED_REUSE_REQUIRED')
    manifest=read(task/'MANIFEST.json')
    for n,h in manifest.items():require(sha((task/n).read_bytes())==h,'TASK_MEMBER:'+n)
    require(file_id(reuse_archive)==file_id(task/'evidence/b6_core3.zip'),'EXACT_TASK_PARENT')
    reuse=authenticate_parent(reuse_root,reuse_archive)
    require(not set(subjects)&set(reuse['subjects']),'COMPLETED_SUBJECT_RERUN_FORBIDDEN')
    root.mkdir(parents=True);t=time.perf_counter();ct=time.process_time()
    old=read(Path(reuse_root)/'METHOD.json');inputs={};references={};preflight={}
    for name in subjects:
        try:
            d=selected(index,name);data=load(d);ident=identity(data)
            g=core.affinity(data['nodes'],data['pairs']);groups,deferred,audit=core.attach(g,data['typed'],ident['cap'])
            require(g['W']>0 and len(groups)>=12,'UNSUPPORTED_CALL_AFFINITY_OR_WORKING_CLUSTERS')
            preflight[name]=dict(status='SUPPORTED',W=g['W'],working_clusters=len(groups),deferred_isolates=len(deferred),N=ident['N'],cap=ident['cap'])
        except Exception as exc:
            preflight[name]=dict(status='UNSUPPORTED_OR_INPUT_FAILURE',error=type(exc).__name__+': '+str(exc));continue
        inputs[name]=dict(descriptor=str(Path(d).resolve()),**ident)
        references[name]=bind_reference(root,name,data)
        print('BOUND',name,preflight[name],flush=True)
    preserved=protected_files(index)
    for p in Path(reuse_root).rglob('*'):
        if p.is_file():preserved[str(p.resolve())]=file_id(p)
    for ref in references.values():preserved.update(ref['source_files'])
    preserved[str(Path(reuse_archive).resolve())]=file_id(reuse_archive)
    publish(root/'PRESERVATION_BEFORE.json',preserved)
    method={k:copy.deepcopy(old[k]) for k in ('condition','origin','graph','isolate','algorithm','selectors','evaluation','sensitivity','repeats','scientific_limits')}
    method.update(version=1,cohort_extension=EXTENSION,cohort_order=list(ORDER),requested_new_subjects=list(subjects),
        frozen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),inputs=inputs,comparators=references,preflight=preflight,
        inherited=reuse,source_closure=closure(),all_ten_preserved=[s['subject_id'] for s in read(index)['subjects']],
        index=dict(path=str(Path(index).resolve()),**file_id(index)),task_bindings={n:file_id(task/n) for n in manifest},
        budget=dict(primary=len(inputs),exact_repeats=len(inputs),storage_repeats=len(inputs),sensitivity=12*len(inputs),
                    maximum_builds=15*len(inputs),primary_cuts=10*len(inputs),per_build_wall_seconds=120,
                    maximum_merges_per_build='N-3',run_wall_seconds=3600,consumer_timeout_seconds=600,model_starts=0,R2_starts=0),
        sensitivity_sidecar=dict(condition='SAVED_SELECTED_PERTURBATION_ON_ORIGINAL_GRAPH_V1',maximum_records=60,
            maximum_evaluator_invocations=60,selection_changes=False,hierarchy_builds=0,
            cache_policy='No cross-parent reuse; every saved-bank parent gets its own exact evaluation binding',
            independent_review=file_id(task/'evidence/SENSITIVITY_PRIMARY_METRICS_INDEPENDENT.json'),
            independent_review_path=str((task/'evidence/SENSITIVITY_PRIMARY_METRICS_INDEPENDENT.json').resolve())),
        freeze_cost=dict(wall_seconds=time.perf_counter()-t,parent_process_cpu_seconds=time.process_time()-ct),
        implementation_scope='Runner cohort/count orchestration and saved-result reporting only; original scientific closure and accepted Windows guard preserved')
    digest=publish(root/'METHOD.json',method);journal(root,dict(kind='METHOD_FROZEN',sha256=digest,new_builds_so_far=0,new_scores_so_far=0))
    print('COHORT_METHOD_FROZEN',digest,'new',list(inputs),'inherited',reuse['subjects'],flush=True)


def sensitivity_evaluate(root, *, mode='evaluate'):
    from . import sidecar
    require(mode in ('evaluate','recover','inspect'),'SIDECAR_MODE')
    root=Path(root)
    if (root/'SENSITIVITY_EVALUATIONS.json').exists() and not (root/'SIDECAR_ENVELOPE.json').exists():
        require(mode!='evaluate','COMPLETED_SIDECAR_NO_RERUN')
        return sidecar.legacy_inspect(root)
    m=read(root/'METHOD.json');r=read(root/'RESULT.json');require(m.get('cohort_extension')==EXTENSION,'COHORT_ONLY')
    require(r['method_sha256']==sha((root/'METHOD.json').read_bytes()),'SIDECAR_RESULT_METHOD')
    resuming=(root/'SENSITIVITY_PLAN.json').exists()
    expected=m['source_closure']
    # New-format same-version recovery needs no historical amendment. A changed
    # wrapper is deliberately blocked until a separately reviewed migration.
    require(closure()==expected,'FROZEN_CODE_CHANGED')
    require(external_eval.code_closure()==m['evaluation']['evaluator_closure'],'EVALUATOR_CHANGED')
    require(not (root/'SENSITIVITY_EVALUATIONS.json').exists(),'COMPLETED_SIDECAR_NO_RERUN')
    authenticate_parent(m['inherited']['root'],m['inherited']['archive'])
    parents=[(Path(m['inherited']['root']),read(Path(m['inherited']['root'])/'RESULT.json'),'INHERITED'),(root,r,'NEW')]
    plan=[];baseline={};data={};cuts={};origin_methods={}
    for origin,result,scope in parents:
        method=read(origin/'METHOD.json')
        for s in result['subjects']:
            name=s['subject'];require(name not in data,'SIDECAR_DUPLICATE_SUBJECT')
            data[name]=load(method['inputs'][name]['descriptor']);origin_methods[name]=file_id(origin/'METHOD.json')
            require(identity(data[name])=={k:v for k,v in method['inputs'][name].items() if k!='descriptor'},'SIDECAR_ORIGINAL_GRAPH_IDENTITY')
            baseline[name]=next(x for x in s['rows'] if x['K']==s['primary']['K'])
            for saved in s['sensitivity']:
                path=origin/'builds'/f"{name}-SENSITIVITY-{saved['ordinal']:02d}.json"
                require(sha(path.read_bytes())==saved['build_sha256'],'SAVED_SENSITIVITY_BANK_CHANGED')
                bank=read(path);cut=next(c for c in bank['cuts'] if c['partition_identity']==saved['selection']['partition_identity'])
                require(cut['K']==saved['selection']['K'],'SAVED_SELECTION_IDENTITY')
                host_validate(data[name],cut)
                cuts[(name,saved['ordinal'])]=cut
                plan.append(dict(subject=name,ordinal=saved['ordinal'],construction_scope=scope,bank_path=str(path.resolve()),
                    bank_sha256=saved['build_sha256'],removed_directed_pair=saved['removed_directed_pair'],
                    K=cut['K'],partition_identity=cut['partition_identity'],assignment_sha256=sha(raw(cut['assignments'])),
                    original_evidence_id=data[name]['ev']['evidence_id'],original_graph_sha256=method['inputs'][name]['complete_external_graph_sha256'],
                    primary_evaluation_id=baseline[name]['evaluation_id']))
    require(len(plan)<=60,'SIDECAR_RECORD_CAP')
    if not resuming and mode!='evaluate':
        require(not (root/'SIDECAR_ENVELOPE.json').exists() and not (root/'SIDECAR_EVENTS.jsonl').exists()
                and not (root/'sidecar-returns').exists() and not (root/'sensitivity-evaluations').exists(),
                'SIDECAR_EVIDENCE_WITHOUT_PLAN')
        return sidecar.summarize([dict(key=f"{x['subject']}-{x['ordinal']:02d}",status='NOT_STARTED',
            charged=False,known_return=False,known_call=False,raw_preserved=False,accepted=False,
            failures=[],receipt=None,row=None,finish=None,partial_files=[]) for x in plan])
    if resuming:require(read(root/'SENSITIVITY_PLAN.json')==plan,'SAVED_PLAN_CHANGED')
    elif mode=='evaluate':publish(root/'SENSITIVITY_PLAN.json',plan)
    else:require(False,'SIDECAR_NO_SAVED_PLAN')
    review_path=Path(m['sensitivity_sidecar']['independent_review_path']);require(file_id(review_path)==m['sensitivity_sidecar']['independent_review'],'REVIEW_BINDING')
    review_rows=read(review_path);review={(x['subject'],x['ordinal']):x for x in review_rows}
    require(len(review)==len(review_rows),'SIDECAR_DUPLICATE_REVIEW')
    # The earlier construction journal cannot contain an unadopted sidecar charge.
    old_events=(root/'EVENTS.jsonl').read_bytes() if (root/'EVENTS.jsonl').exists() else b''
    require(not old_events or old_events.endswith(b'\n'),'SIDECAR_TORN_LEGACY_JOURNAL')
    from va.common import decode
    require(not any(decode(line).get('kind','').startswith('SIDECAR_') for line in old_events.splitlines()),'SIDECAR_LEGACY_START_REQUIRES_REVIEW')
    envelope=dict(schema=sidecar.REVISION,method=file_id(root/'METHOD.json'),
        plan=file_id(root/'SENSITIVITY_PLAN.json'),result=file_id(root/'RESULT.json'),
        inherited_result=file_id(Path(m['inherited']['root'])/'RESULT.json'),
        wrapper_closure=closure(),evaluator_closure=external_eval.code_closure(),review=file_id(review_path),
        original_events_sha256=sha(old_events))
    ep=root/'SIDECAR_ENVELOPE.json'
    if ep.exists():require(read(ep)==envelope,'SIDECAR_ENVELOPE_CHANGED')
    else:
        require(mode=='evaluate' and not resuming,'SIDECAR_VERSIONED_ENVELOPE_REQUIRED')
        publish(ep,envelope)
    requests={};by_key={}
    for item in plan:
        name=item['subject'];key=f"{name}-{item['ordinal']:02d}";cut=cuts[(name,item['ordinal'])]
        require(key not in requests,'SIDECAR_DUPLICATE_OCCURRENCE')
        ev=data[name]['ev'];require(ev['descriptor_sha256']==identity(data[name])['descriptor_sha256'],'SIDECAR_EVIDENCE_DESCRIPTOR')
        binding=dict(evidence_id=ev['evidence_id'],descriptor_sha256=ev['descriptor_sha256'],
            state_id=item['partition_identity'],condition=m['sensitivity_sidecar']['condition'],parent=item['bank_sha256'],
            raw_membership_sha256=sha(raw(cut['assignments'])),code_closure=external_eval.code_closure())
        requests[key]=dict(schema=sidecar.REVISION,envelope_sha256=sidecar.digest(envelope),item=item,
            method=file_id(root/'METHOD.json'),origin_method=origin_methods[name],plan=file_id(root/'SENSITIVITY_PLAN.json'),
            input_identity=identity(data[name]),evidence_sha256=sha(raw(ev)),returned_binding=binding,
            baseline=baseline[name],baseline_sha256=sha(raw(baseline[name])),review=file_id(review_path),
            reviewer=review.get((name,item['ordinal'])))
        by_key[key]=(data[name],cut)
    def measure(key):
        d,c=by_key[key];b=requests[key]['returned_binding']
        return external_eval.measure(d['ev'],c['assignments'],state_id=b['state_id'],condition=b['condition'],parent=b['parent'])
    def support(key):
        d,c=by_key[key];return independent(d['nodes'],d['pairs'],c['assignments'])
    from unittest.mock import patch
    def forbidden(*a,**kw):raise RuntimeError('SIDECAR_FORBIDDEN_CONSTRUCTION_OR_DISPATCH')
    with patch('va_struct_core.core.build',side_effect=forbidden),patch('va.receiver.invoke',side_effect=forbidden),patch('subprocess.run',side_effect=forbidden),patch('socket.socket',side_effect=forbidden):
        return sidecar.execute(root,requests,measure,support,mode=mode)
