"""Opt-in metric profile on the maintained selected-only delivery infrastructure."""
import argparse
import subprocess
import sys
import traceback
import zipfile
from functools import partial
from types import SimpleNamespace
from pathlib import Path
from va.common import raw, read, decode, sha, require
from va import external_eval
from . import selected_delivery as delivery, metric_search as search, metric_contract, baseline, baseline_only, storage, runner

CONDITION='VA-B6-METRIC-GUIDED-13'
SCHEMA='VA-B6-METRIC-GUIDED-DELIVERY-1'
ALGORITHM=dict(mode=search.MODE,K=list(range(3,13)),epsilon=search.EPS,metric_ids=search.IDS,
               limits=search.LIMITS,selector='ORIGINAL_RANGE_MAX_MIN_SUM_PARETO_SAFE',
               mutable='POSITIVE_NONSELF_DEGREE',ratio_guard='IFN_DENOMINATOR_ONLY')
EXTRA=('BACKEND.json','EQUIVALENCE.json','EVAL_VIEW.json','SEARCH.json')


def for_profile(name,trial_backend=None,search_seconds=None):
    trial_backend=trial_backend or ('exact-v1' if name=='practical-v1' else 'reference')
    require(trial_backend in ('reference','exact-v1'),'METRIC_UNKNOWN_TRIAL_BACKEND')
    require(name=='practical-v1' or search_seconds is None,'SEARCH_SECONDS_REQUIRES_PRACTICAL_PROFILE')
    if name in (True,'parent-v1',None):
        require(trial_backend=='reference','EXACT_BACKEND_REQUIRES_WORK_V2')
        return sys.modules[__name__]
    require(name in ('work-v2','practical-v1'),'METRIC_UNKNOWN_PROFILE')
    from . import deterministic_search
    api=SimpleNamespace(CONDITION='VA-B6-DETERMINISTIC-SEARCH-13B',SCHEMA='VA-B6-METRIC-GUIDED-DELIVERY-2',
        ALGORITHM=dict(ALGORITHM,mode=deterministic_search.MODE,schedule=deterministic_search.SCHEDULE,
                       normal_stop='DETERMINISTIC_WORK',watchdog_status=deterministic_search.SAFETY),
        SEARCH=deterministic_search.search,validate_work=deterministic_search.validate_work)
    if trial_backend=='exact-v1':
        from . import exact_trials
        api.TRIAL_BACKEND=exact_trials.BACKEND
        api.SEARCH=partial(deterministic_search.search,trial_backend=trial_backend)
    if name=='practical-v1':
        from . import search_runtime
        require(trial_backend=='exact-v1','PRACTICAL_REQUIRES_EXACT_V1')
        api.RUNTIME=search_runtime.practical(search_runtime.DEFAULT_SECONDS if search_seconds is None else search_seconds)
        api.CONDITION='VA-B6-PRACTICAL-SEARCH-1'
        api.SCHEMA='VA-B6-METRIC-GUIDED-DELIVERY-3'
        api.ALGORITHM=dict(api.ALGORITHM,limits=dict(api.ALGORITHM['limits'],seconds=api.RUNTIME['search_seconds']))
        api.SEARCH=partial(api.SEARCH,runtime=api.RUNTIME)
        api.validate_work=partial(deterministic_search.validate_work,expected_runtime=api.RUNTIME)
    for name in ('freeze','prepare','validate_search','authenticate'):
        setattr(api,name,partial(globals()[name],profile=api))
    for name in ('source_files','inspect','export','verify','fresh_verify','derived','evaluate'):
        setattr(api,name,globals()[name])
    return api


def from_method(method):
    schemas={SCHEMA:'parent-v1','VA-B6-METRIC-GUIDED-DELIVERY-2':'work-v2','VA-B6-METRIC-GUIDED-DELIVERY-3':'practical-v1'}
    require(method.get('schema') in schemas,'METRIC_UNKNOWN_SCHEMA')
    name=schemas[method['schema']];seconds=None
    if name=='practical-v1':
        from . import search_runtime
        seconds=search_runtime.validate(method.get('runtime_profile'))['search_seconds']
    else:require('runtime_profile' not in method,'METRIC_LEGACY_RUNTIME')
    backend=method.get('trial_scoring_backend')
    if backend is not None:
        from . import exact_trials
        require(backend==exact_trials.BACKEND,'METRIC_TRIAL_BACKEND_IDENTITY')
    return for_profile(name,'exact-v1' if backend else 'reference',seconds)


def freeze(root, method, data, *, profile=None):
    profile=profile or for_profile(None)
    ev=data['ev']
    view=dict(population=sorted(ev['population']),graph=ev['graph'],evidence_id=ev['evidence_id'],
              descriptor_sha256=ev['descriptor_sha256'],manifest_sha256=ev['manifest_sha256'],
              bridge=ev['bridge'],scientific_binding=ev['scientific_binding'],
              graph_support={k:v for k,v in ev['support']['graph'].items() if k!='observations'})
    storage.publish(root/'EVAL_VIEW.json',view)
    method.update(schema=profile.SCHEMA,condition=profile.CONDITION,algorithm=profile.ALGORITHM,metric_code_closure=external_eval.code_closure(),
                  view_sha256=sha(raw(view)),claim_class='METRIC_GUIDED_DEVELOPMENT',
                  original_selector='MOD_PEAK_PRIMARY',optimization_disclosed=True)
    if hasattr(profile,'TRIAL_BACKEND'):method['trial_scoring_backend']=profile.TRIAL_BACKEND
    if hasattr(profile,'RUNTIME'):method['runtime_profile']=profile.RUNTIME


def prepare(root,data,bank,state, *, profile=None):
    implementation=search.search if profile is None else profile.SEARCH
    result=implementation(read(root/'EVAL_VIEW.json'),bank,len(data['nodes'])//2,lambda c:storage.host_validate(data,c))
    digest=storage.publish(root/'SEARCH.json',result)
    runner.journal(root,dict(kind='METRIC_SELECTION',sha256=digest,selected=result['views']['M']['cut']['partition_identity']))
    state['metric_search']=dict(activity=result['activity'],wall_seconds=result['wall_seconds'],stop=result['stop'],reason=result['reason'])
    if profile is not None and hasattr(profile,'RUNTIME'):
        state['metric_search'].update(search_completion=result['work_status'],warning=partial_warning(result))
        if partial_warning(result):print(partial_warning(result),file=sys.stderr,flush=True)
    return result['views']['M']['cut']


def partial_warning(result):
    return ('INCOMPLETE_SAFETY: search allowance exhausted; only fully committed, validated incumbents are delivered. Usable WITH LIMITATIONS; completion and repeatability are not established.' if result['work_status']=='INCOMPLETE_SAFETY' else None)


def validate_search(files,method,bank,anchor_selection, *, profile=None):
    profile=profile or for_profile(None)
    require(method['execution_backend']['engine']=='cached-v1' and method['expected_bank_sha256'],'METRIC_ORIGINAL_BACKEND')
    require(method['source_closure']==baseline_only.code_bindings(),'METRIC_SOURCE_CLOSURE')
    require(method['metric_code_closure']==external_eval.code_closure(),'METRIC_AUTHORITY_CLOSURE')
    view=decode(files['EVAL_VIEW.json']);result=decode(files['SEARCH.json']);binding=method['input']
    if hasattr(profile,'RUNTIME'):
        require(method.get('runtime_profile')==profile.RUNTIME,'METRIC_METHOD_RUNTIME_BINDING')
    if hasattr(profile,'TRIAL_BACKEND'):
        from . import exact_trials
        require(method.get('trial_scoring_backend')==result.get('trial_backend')==profile.TRIAL_BACKEND,'METRIC_TRIAL_BACKEND_BINDING')
        exact_trials.validate_diagnostics(result)
    else:require('trial_scoring_backend' not in method and 'trial_backend' not in result and 'backend_diagnostics' not in result,'METRIC_REFERENCE_BACKEND_BINDING')
    require(sha(files['EVAL_VIEW.json'])==method['view_sha256'] and view['descriptor_sha256']==binding['descriptor_sha256'] and
            view['manifest_sha256']==binding['manifest_sha256'] and sha(raw(sorted(view['population'])))==binding['population_sha256'] and
            view['bridge']==external_eval.BRIDGE,'METRIC_VIEW_BINDING')
    require(result['mode']==profile.ALGORITHM['mode'] and result['metric_ids']==search.IDS,'METRIC_RULE_BINDING')
    originals=result['original'];refined=result['refined']
    require(len(originals)==len(refined)==len(result['paths'])==10,'METRIC_COMPLETE_CANDIDATES')
    components=decode(files['components.json'])
    data=dict(nodes=view['population'],e=dict(constraints=binding['constraints'],consumption_profile=binding['consumption_profile'],
              components={c['component_id']:c['component_id'] for c in components},
              component_entities={c['component_id']:c['entity_ids'] for c in components},masses={c['component_id']:1 for c in components}))
    active={u for a,b,n in view['graph']['positive_pairs'] if a!=b for u in (a,b)}
    for original,refinement,path,control in zip(originals,refined,result['paths'],bank['cuts']):
        require(original['cut']==search.cut(control['groups']) and original['origin']=='ORIGINAL','METRIC_ORIGINAL_BANK_BINDING')
        require(original['cut']['K']==refinement['cut']['K']==path['K'] and path['seed']==original['cut']['partition_identity'],'METRIC_PATH_SEED')
        require(0<=path['trials']<=250000 and path['accepted_moves']==len(path['trace'])<=25,'METRIC_PATH_BUDGET')
        require(sum(n['scored'] for n in path['neighborhoods'])==path['trials'] and
                all(0<=n['scored']<=n['size'] and (not n['complete'] or n['scored']==n['size']) for n in path['neighborhoods']),'METRIC_NEIGHBORHOOD_ACCOUNTING')
        current=original
        for move in path['trace']:
            c=move['after'];require(move['before']==current['cut']['partition_identity'] and c['K']==path['K'],'METRIC_MOVE_CHAIN')
            # Group labels may be reordered; identify the single legal transfer or exchange by set changes.
            before=[set(g) for g in current['cut']['groups']];after=[set(g) for g in c['groups']]
            old=[g for g in before if g not in after];new=[g for g in after if g not in before]
            require(len(old)==len(new)==2,'METRIC_MOVE_DOMAIN')
            legal=False
            for x,y in (new,new[::-1]):
                out=old[0]-x;back=x-old[0]
                if y==(old[1]-back)|out and out|back<=active:
                    if move['kind']=='TRANSFER' and len(out)+len(back)==1:legal=True
                    if move['kind']=='EXCHANGE' and len(out)==len(back)==1:legal=True
            require(legal,'METRIC_ILLEGAL_OR_LOCKED_MOVE')
            actual=search.score(view,c);require(actual==move['metrics'],'METRIC_TRACE_SCORE');storage.host_validate(data,c)
            require(search.safe(actual,current['metrics']) and search.strict(actual,current['metrics']) and search.safe(actual,original['metrics']),'METRIC_PARETO_TRACE')
            current=dict(cut=c,metrics=actual)
        require(current['cut']==refinement['cut'] and path['endpoint']==refinement['cut']['partition_identity'],'METRIC_ENDPOINT_TRACE')
        for row in (original,refinement):
            require(search.score(view,row['cut'])==row['metrics'],'METRIC_REPORTED_KERNEL');storage.host_validate(data,row['cut'])
    require(result['scales']==search.scales_for(originals),'METRIC_ORIGINAL_SCALES')
    anchor=next(r for r in originals if r['cut']['K']==anchor_selection['K'])
    main,diag=search.choose(originals+refined,anchor,result['scales']);sel,sdiag=search.choose(originals,anchor,result['scales'])
    require(result['views']==dict(A=anchor,S=sel,F=next(r for r in refined if r['cut']['K']==anchor_selection['K']),M=main) and
            raw(result['diagnostics'])==raw(diag) and raw(result['selection_only_diagnostics'])==raw(sdiag),'METRIC_FINAL_SELECTION')
    events=baseline.journal(files['EVENTS.jsonl']);selected=[e for e in events if e['kind']=='METRIC_SELECTION']
    require(len(selected)==1 and selected[0]['sha256']==sha(files['SEARCH.json']) and selected[0]['selected']==main['cut']['partition_identity'],'METRIC_SEARCH_EVENT')
    require(next(i for i,e in enumerate(events) if e['kind']=='BANK_VALIDATED')<events.index(selected[0])<next(i for i,e in enumerate(events) if e['kind']=='CONSUMER_ENTER'),'METRIC_SELECTION_ORDER')
    if hasattr(profile,'validate_work'):profile.validate_work(result,view,len(view['population'])//2)
    return main['cut']


def source_files(root):
    root=Path(root);require(not list(root.glob('candidates/**/SEAL.json')),'METRIC_ALTERNATIVE_SEALS_FORBIDDEN')
    return {n:(root/n).read_bytes() for n in delivery.BASE_FILES+EXTRA}


def authenticate(files, *, profile=None):
    profile=profile or from_method(decode(files['METHOD.json']))
    ready=delivery.authenticate_profile(files,profile);result=decode(files['SEARCH.json'])
    ready['anchor_selection']=ready.pop('selection')
    ready.update(metric_selection=dict(K=result['views']['M']['cut']['K'],partition_identity=result['views']['M']['cut']['partition_identity'],
                                      metrics=result['views']['M']['metrics'],reason=result['reason'],stop=result['stop']),
                 view_sha256=sha(files['EVAL_VIEW.json']),search_sha256=sha(files['SEARCH.json']))
    if hasattr(profile,'RUNTIME'):
        ready.update(runtime_profile=profile.RUNTIME,search_completion=result['work_status'],warning=partial_warning(result))
    return ready


def derived(files): return {}


def inspect(root):
    try:return dict(status='READY',readiness=authenticate(source_files(root)))
    except Exception as exc:return dict(status='UNAVAILABLE',error=str(exc))


def verify(path,expected_sha256=None):
    if expected_sha256:require(sha(Path(path).read_bytes())==expected_sha256,'METRIC_CAPSULE_HASH')
    result=baseline_only.verify_report(path)
    with zipfile.ZipFile(path) as z:
        names=delivery.BASE_FILES+EXTRA
        require(set(z.namelist())==set(names)|{'MANIFEST.json','READY.json'},'METRIC_CAPSULE_MEMBERS')
        require(decode(z.read('MANIFEST.json'))['schema']==from_method(decode(z.read('METHOD.json'))).SCHEMA,'METRIC_CAPSULE_SCHEMA')
        ready=authenticate({n:z.read(n) for n in names});require(decode(z.read('READY.json'))==ready,'METRIC_READY_BINDING')
    return dict(result,subject=ready['subject'],selected=ready['selected'],scientific_dispatches=0,host_validation_cut_occurrences=10,
                structural_verification='Saved trace and all reported endpoint kernel recomputation')


def export(root,output):
    files=source_files(root);ready=authenticate(files);require(read(Path(root)/'READY.json')==ready,'METRIC_READY_REQUIRED')
    delivery.write_zip(output,dict(files,**{'READY.json':raw(ready)}));return verify(output)


def fresh_verify(path):
    script='import sys;sys.path.insert(0,sys.argv[1]);from va_struct_core.metric_delivery import main;sys.argv=["metric_delivery","verify","--capsule",sys.argv[2],"--expected-sha256",sys.argv[3]];main()'
    command=[sys.executable,'-I','-B','-c',script,str(runner.MAINTAINED/'source'),str(path),sha(Path(path).read_bytes())]
    p=subprocess.run(command,capture_output=True,text=True,encoding='utf8',timeout=120)
    require(p.returncode==0,'METRIC_FRESH_VERIFY:'+p.stderr)
    return dict(command=command,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr,verification=decode(p.stdout),scope='FRESH_PROCESS_SAVED_ONLY_VERIFICATION')


def capture(folder,ev,row,*,state_id,parent,state,condition=CONDITION):
    context=metric_contract.from_membership(ev,row['cut']['assignments'],state_id=state_id,parent=parent,condition=condition,
                                           code_closure=external_eval.code_closure(),K=row['cut']['K'])
    storage.publish(folder/'REQUEST.json',dict(context=context,assignments=row['cut']['assignments']))
    state['activity']['evaluator_calls']+=1
    runner.journal(folder.parent.parent,dict(kind='FULL_EVALUATOR_ENTER',occurrence=folder.name))
    payload=external_eval.measure(ev,row['cut']['assignments'],state_id=state_id,parent=parent,condition=condition)
    digest=storage.publish(folder/'RAW.json',payload)
    storage.publish(folder/'CAPTURE.json',dict(raw_sha256=digest,returned=True,request_sha256=sha((folder/'REQUEST.json').read_bytes())))
    accepted=metric_contract.validate(payload,context)
    search.check_agreement(dict(K=payload['K'],R=sum(payload['metrics']['IFN']['support']['provider_counts'].values()),
                               **{k:payload['metrics'][k]['value'] for k in search.IDS}),row['metrics'])
    storage.publish(folder/'ACCEPTED.json',accepted)
    return accepted


def evaluate(root,data,state,*,reference=None):
    result=read(root/'SEARCH.json');parent=sha((root/'METHOD.json').read_bytes());p0=read(root/'selected/P0.jsonl')
    condition=read(root/'METHOD.json')['condition']
    if reference is not None:
        # Reuse is independently bound to this request's evidence, membership and
        # unchanged authority. A historical occurrence is never relabelled fresh.
        prior=[];reference=Path(reference)
        for role in ('M','A'):
            folder=reference/'evaluation'/role
            if not (folder/'REQUEST.json').is_file():continue
            req=read(folder/'REQUEST.json');context=req['context'];b=context['binding']
            expected=metric_contract.from_membership(data['ev'],req['assignments'],state_id=b['state_id'],parent=b['parent'],condition=b['condition'],code_closure=external_eval.code_closure(),K=context['K'])
            require(context==expected,'METRIC_REUSE_CONTEXT')
            payload=read(folder/'RAW.json');accepted=metric_contract.validate(payload,expected)
            require(accepted==read(folder/'ACCEPTED.json') and sha((folder/'RAW.json').read_bytes())==read(folder/'CAPTURE.json')['raw_sha256'] and
                    sha((folder/'REQUEST.json').read_bytes())==read(folder/'CAPTURE.json')['request_sha256'],'METRIC_REUSE_CAPTURE')
            prior.append((req['assignments'],payload,dict(historical=True,path=str(folder),evaluation_id=accepted['evaluation_id'],request_sha256=sha((folder/'REQUEST.json').read_bytes()),raw_sha256=accepted['payload_sha256'])))
        evaluated={}
        for role in ('M','A'):
            row=result['views'][role];match=next((x for x in prior if x[0]==row['cut']['assignments']),None)
            if match:
                payload=match[1];search.check_agreement(dict(K=payload['K'],R=sum(payload['metrics']['IFN']['support']['provider_counts'].values()),**{k:payload['metrics'][k]['value'] for k in search.IDS}),row['metrics'])
                evaluated[role]=match[2];storage.publish(root/('evaluation/'+role+'_REUSE.json'),match[2]);continue
            if role=='M':state_id=p0['validated_state']['state_id']
            else:
                cfg=dict(data['configuration'],num_services=row['cut']['K'],service_ids=[f'S{i:02d}' for i in range(1,row['cut']['K']+1)])
                state_id=baseline.PilotState.from_candidate(data['e']['input_id'],row['cut']['assignments'],baseline.PilotConfig.from_dict(cfg)).state_id
            evaluated[role]=capture(root/('evaluation/'+role),data['ev'],row,state_id=state_id,parent=parent,state=state,condition=condition)
        return evaluated
    require(condition==CONDITION,'WORK_PROFILE_EVALUATION_REFERENCE_REQUIRED')
    m=capture(root/'evaluation/M',data['ev'],result['views']['M'],state_id=p0['validated_state']['state_id'],parent=parent,state=state)
    a=result['views']['A'];selected=result['views']['M']
    if a['cut']==selected['cut']:
        reuse=dict(reused='M',reason='EXACT_A_M_MEMBERSHIP',evaluation_id=m['evaluation_id']);storage.publish(root/'evaluation/A_REUSE.json',reuse)
        return dict(A=reuse,M=m)
    cfg=dict(data['configuration'],num_services=a['cut']['K'],service_ids=[f'S{i:02d}' for i in range(1,a['cut']['K']+1)])
    state_id=baseline.PilotState.from_candidate(data['e']['input_id'],a['cut']['assignments'],baseline.PilotConfig.from_dict(cfg)).state_id
    av=capture(root/'evaluation/A',data['ev'],a,state_id=state_id,parent=parent,state=state)
    return dict(A=av,M=m)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('run','verify','inspect'))
    for name in ('descriptor','subject','expected-descriptor-sha256','expected-manifest-sha256','expected-source-sha256','expected-bank-sha256','output','capsule','expected-sha256','root','evaluation-reference'):p.add_argument('--'+name)
    p.add_argument('--evaluate',action='store_true');p.add_argument('--profile',choices=('parent-v1','work-v2','practical-v1'),default='parent-v1')
    p.add_argument('--search-seconds',type=float)
    p.add_argument('--trial-backend',choices=('reference','exact-v1'));a=p.parse_args();code=0
    if a.command=='verify':delivery.saved_guard();result=verify(a.capsule,a.expected_sha256)
    elif a.command=='inspect':delivery.saved_guard();result=inspect(a.root)
    else:
        require(all((a.output,a.descriptor,a.subject,a.expected_descriptor_sha256,a.expected_manifest_sha256,a.expected_bank_sha256)),'METRIC_EXPLICIT_INPUTS')
        result,code=delivery.execute(a.output,a.descriptor,a.subject,a.expected_descriptor_sha256,a.expected_manifest_sha256,a.expected_source_sha256,
                                    engine='cached-v1',expected_bank_sha256=a.expected_bank_sha256,metric_guided=True if a.profile=='parent-v1' else a.profile,evaluate=a.evaluate,evaluation_reference=a.evaluation_reference,trial_backend=a.trial_backend,search_seconds=a.search_seconds)
    print(raw(result).decode(),end='',flush=True)
    if code:raise SystemExit(code)


if __name__=='__main__':main()
