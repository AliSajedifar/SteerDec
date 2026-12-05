"""Reproducible CPU experiment. Freeze first, then run exactly the declared bank."""
import argparse
import copy
import datetime
import io
import json
import os
import platform
import sys
import time
import zipfile
from pathlib import Path
from va.common import read, raw, sha, require
from va.receiver import selected
from . import CONDITION, core
from .storage import load, host_validate, seal, publish, retained
from .checks import run_tests, independent

NAMES=('jpetstore','plants','acemair')
HERE=Path(__file__).resolve().parent
MAINTAINED=HERE.parents[1]
REPO=MAINTAINED.parents[1]


def file_id(path):
    p=Path(path); b=p.read_bytes(); return dict(bytes=len(b),sha256=sha(b))


def journal(root, record):
    with (Path(root)/'EVENTS.jsonl').open('ab') as f:
        f.write(raw(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),**record))); f.flush(); os.fsync(f.fileno())


def closure():
    return {p.relative_to(MAINTAINED).as_posix():sha(p.read_bytes()) for p in sorted(HERE.glob('*.py')) if p.name not in ('report.py','cohort_report.py')}


def protected_files(index):
    """Snapshot maintained old code, ten publication bindings and historical deliveries."""
    paths=[Path(index)]
    for p in (MAINTAINED/'source').rglob('*.py'):
        if not p.is_relative_to(HERE): paths.append(p)
    for d in MAINTAINED.glob('delivery*'):
        if d.is_dir(): paths.extend(p for p in d.iterdir() if p.is_file())
    for row in read(index)['subjects']:
        d=Path(row['descriptor']); paths.extend([d,d.parent/'manifest.json'])
    for p in (MAINTAINED/'b6_references').glob('*.json'):paths.append(p)
    return {str(p.resolve()):file_id(p) for p in sorted(set(paths))}


def identity(data):
    return dict(descriptor_sha256=sha(Path(data['descriptor']).read_bytes()),manifest_sha256=data['manifest_sha256'],
                input_id=data['e']['input_id'],population_sha256=sha(raw(sorted(data['nodes']))),
                graph_sha256=sha(raw(sorted(data['pairs']))),complete_external_graph_sha256=sha(raw(data['ev']['graph'])),
                evidence_id=data['ev']['evidence_id'],typed_sha256=sha(raw(sorted(data['typed'],key=lambda r:r['id']))),
                components_sha256=sha(raw(read(Path(data['descriptor']).parent/data['descriptor_record']['roles']['components']))),
                N=len(data['nodes']),cap=data['e']['constraints']['max_mass'],constraints=data['e']['constraints'],
                directed_nonself_pairs=len(data['pairs']),nonself_sites=sum(p[2] for p in data['pairs']),
                call_isolates=sum(d==0 for d in core.affinity(data['nodes'],data['pairs'])['degree'].values()),
                consumption_profile=data['e']['consumption_profile'],typed_audit=data['typed_audit'])


def freeze(root,index,task):
    root=Path(root);require(not root.exists(),'FRESH_ROOT_REQUIRED');root.mkdir(parents=True)
    t=time.perf_counter();cpu=time.process_time(); task=Path(task)
    manifest=read(task/'MANIFEST.json')
    for n,expected in manifest['files'].items():require(file_id(task/n)==expected,'TASK_MEMBER:'+n)
    selection=read(task/'SELECTION.json'); require(tuple(s['subject'] for s in selection['active_subjects'])==NAMES,'TASK_SUBJECTS')
    run_tests(root/'SYNTHETIC.json')
    source=closure(); frozen={}; reference={}
    # Authenticate comparator lineage against the unchanged task evidence.
    with zipfile.ZipFile(task/'evidence/b6_stable_reviews.zip') as z:
        total=z.read('evidence/current/va_total3_result.zip')
        with zipfile.ZipFile(io.BytesIO(total)) as z2:
            refs={r['subject']:r['predesignated_references'] for r in map(json.loads,z2.read('EVALUATIONS.jsonl').splitlines())}
    for name in NAMES:
        d=selected(index,name); data=load(d); ident=identity(data)
        expected=next(s for s in selection['active_subjects'] if s['subject']==name)
        require(ident['descriptor_sha256']==expected['descriptor_sha256'] and ident['consumption_profile']['profile_sha256']==expected['consumption_profile_sha256'],'EXACT_TASK_PROFILE')
        frozen[name]=dict(descriptor=str(d.resolve()),**ident)
        rpath=MAINTAINED/'b6_references'/(name+'.json'); rr=read(rpath)
        # TOTAL3 appended its K12-control audit to the same five reference P0s.
        # That extra audit is not an additional comparator for this experiment.
        require(rr=={k:v for k,v in refs[name].items() if k!='same_k_k12'}, 'PREDECLARED_REFERENCE_PACKET_IDENTITY:'+name)
        reference[name]=dict(path=str(rpath),**file_id(rpath),evidence_id=rr['evidence_id'],
                            records=[dict(label=r['label'],condition=r['condition'],K=r['evaluation']['K'],
                                          parent_sha256=r['parent_sha256'],P0_record_hash=r['P0_record_hash'],
                                          state_sha256=sha(raw(r['state'])),evaluation_id=r['evaluation']['evaluation_id']) for r in rr['records']])
        print('BOUND',name,ident['N'],ident['cap'],ident['directed_nonself_pairs'],ident['nonself_sites'],ident['call_isolates'],flush=True)
    protected=protected_files(index);publish(root/'PRESERVATION_BEFORE.json',protected)
    method=dict(condition=CONDITION,version=1,origin='CPU_STRUCTURAL',frozen_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                inputs=frozen,comparators=reference,comparison_source=dict(archive_sha256=sha(total),member='EVALUATIONS.jsonl',role='COMPARISON_ONLY_NEVER_CONSTRUCTOR_INPUT'),
                all_ten_preserved=[s['subject_id'] for s in read(index)['subjects']],index=dict(path=str(Path(index).resolve()),**file_id(index)),
                source_closure=source,task_bindings={n:file_id(task/n) for n in manifest['files']},
                graph=dict(contract='va.external_eval.call_graph; CALLSITE_TARGET_ENTITY',weights='w=1+ln(c) after directed site aggregation; a=w_uv+w_vu; self edges excluded',
                           evaluator_unchanged=True,typed_edges_are_calls=False,constructor_is_R2_Q=False),
                isolate=dict(version='UNIQUE_BEST_INCIDENT_TYPED_TARGET_V1',kind_priority=core.PRIORITY,
                             admitted='RESOLVED_LOCAL, both endpoints lifted through complete entity/declaration owner chain; one-hop isolate-to-originally-connected TYPE only',
                             direction='Both incoming/outgoing relations considered; original direction/ID/span retained',
                             uniqueness='Unique best-priority TYPE target, not first record; accumulated attachment mass must fit',
                             iteration='Ascending immutable isolate ID',deferred='Smallest residual-capacity group; tie lexicographic sorted current members',
                             scope='Constructor pre-attachment only; not atoms, must-links or R2 locks; full cuts may be non-nested'),
                algorithm=dict(merging='Legal positive-E pairs preferred; maximum gain E/W-D_A*D_B/(2W^2); negative gains allowed',
                               ties='Within 1e-12 of maximum, smaller combined mass, then lexicographic (sorted A, sorted B)',
                               stable_reductions='Sorted immutable IDs and math.fsum',epsilon=core.EPS,K=list(core.KS),
                               unsupported='Nonunit/non-singleton atoms, extras, different mass profile, zero W, fewer than12 working clusters'),
                selectors=dict(primary='MOD_PEAK_PRIMARY',formula='sum(L_s/W-(D_s/(2W))^2)',ties='Within1e-12 then smallerK then canonical partition identity',
                               plateau_absolute=.01,secondary='PARETO_MINIMAX_RELATIVE_REGRET_V1',secondary_role='DIAGNOSTIC_ONLY_NO_FALLBACK',
                               secondary_sha256=sha((MAINTAINED/'source/va_k12/selector.py').read_bytes())),
                evaluation=dict(primary=['SM','Static_ICP','IFN'],practical_tolerances=dict(SM=.02,Static_ICP=.05,IFN=.5),
                                practical_rule='Within box if no worse beyond each tolerance against at least one complete predesignated reference; descriptive only',
                                background='All four unchanged, no gates',evaluator_closure=__import__('va.external_eval',fromlist=['code_closure']).code_closure()),
                budget=dict(primary=3,exact_repeats=3,storage_repeats=3,sensitivity=36,maximum_builds=45,maximum_merges_per_build='N-3',
                            per_build_wall_seconds=120,consumer_timeout_seconds=600,run_wall_seconds=3600,model_starts=0,R2_starts=0),
                sensitivity=dict(pairs_per_subject=12,selection='Lowest SHA256(UTF8(subject + "|" + canonical_source + "|" + canonical_target))',
                                 intervention='Remove exactly one directed nonself aggregate pair from constructor only; retain all TYPEs/typed records/external evidence',
                                 disagreement='Pair co-membership fraction, label-invariant; own-selected crossK and original selectedK',external_scoring=False),
                repeats=dict(exact='Fresh output, identical immutable data',storage='Shuffle full fact-record traversal and pair order; rename DISPLAY handles; canonical IDs unchanged',
                             graph_isomorphism_claim=False),
                implementation_defects=[dict(phase='PRE_FREEZE',issue='Comparator binder compared TOTAL3 extra same_k_k12 audit metadata with the original five-reference object',
                                             correction='Authenticate all original fields/records exactly, exclude only the separately labelled extra control audit',new_project_builds=0,new_project_scores=0)],
                scientific_limits='No optimality, architectural accuracy, independent validation, R2 readiness, model advice, fallback or automatic promotion claim',
                freeze_cost=dict(wall_seconds=time.perf_counter()-t,parent_process_cpu_seconds=time.process_time()-cpu),
                environment=dict(python=sys.version,platform=platform.platform()))
    digest=publish(root/'METHOD.json',method);journal(root,dict(kind='METHOD_FROZEN',sha256=digest,project_builds_so_far=0,new_project_scores_so_far=0))
    print('METHOD_FROZEN',digest,flush=True)


def guard_consumers(descriptors,receipts):
    """No sockets/commands except the exact original data-only consumer invocation."""
    allowed={str((Path(d).parent/read(d)['roles']['consumer']).resolve()) for d in descriptors}
    import subprocess
    original_run=subprocess.run; authorized=[]
    def consumer_run(argv, *args, **kwargs):
        require(isinstance(argv,list) and len(argv)>5 and argv[1:3]==['-I','-B'] and str(Path(argv[3]).resolve()) in allowed and argv[4]=='bind','ONLY_ORIGINAL_DATA_CONSUMER_ALLOWED')
        authorized.append(subprocess.list2cmdline(argv) if os.name=='nt' else argv)
        try:return original_run(argv,*args,**kwargs)
        finally:authorized.pop()
    subprocess.run=consumer_run
    def audit(event,args):
        if event.startswith('socket.') or event in ('os.system','os.posix_spawn','os.spawn'):raise RuntimeError('CPU_ONLY_FORBIDDEN:'+event)
        if event=='subprocess.Popen':
            argv=args[1]
            require(authorized and argv==authorized[-1],'ONLY_ORIGINAL_DATA_CONSUMER_ALLOWED')
            receipts.append(dict(command=argv,scope='DATA_ONLY_BIND'))
    sys.addaudithook(audit)


def run(root, *, resume_integration=False):
    from va.external_eval import measure, code_closure
    from va_k12.evaluate import comparison,PRIMARY
    from va_k12.selector import select as rival
    root=Path(root);method=read(root/'METHOD.json');mh=sha((root/'METHOD.json').read_bytes())
    names=tuple(method['inputs'])
    maximum_builds=method['budget']['maximum_builds']; primary_count=10*len(names)
    require(not (root/'RESULT.json').exists(),'COMPLETED_RUN_NO_RERUN')
    current=closure();old=method['source_closure']
    events=list(map(json.loads,(root/'EVENTS.jsonl').read_bytes().splitlines()))
    if resume_integration:
        require({k:v for k,v in current.items() if not k.endswith('/runner.py')}=={k:v for k,v in old.items() if not k.endswith('/runner.py')},'SCIENTIFIC_CODE_CHANGED')
        amendment=dict(kind='INTEGRATION_DEFECT_CORRECTION',original_method_sha256=mh,source_before=old,source_after=current,
                       defect='Windows subprocess audit event serializes argv as a command string; list-only guard rejected original data consumer before dispatch',
                       change='Validate original argv in narrow subprocess.run wrapper and require exact OS serialization at audit boundary; reuse persisted successful builds without new construction',
                       prior_failed_process_wall_seconds=.9653365,prior_failed_process_cpu_seconds=None,prior_consumer_starts=0,prior_model_starts=0,prior_R2_starts=0,
                       scientific_rules_changed=False,new_project_scores_before_fix=0)
        publish(root/'INTEGRATION_AMENDMENT.json',amendment)
        journal(root,amendment)
    else:require(current==old,'FROZEN_SOURCE_CHANGED')
    require(code_closure()==method['evaluation']['evaluator_closure'],'EVALUATOR_CHANGED')
    prior_starts=[x for x in events if x.get('kind')=='BUILD_START']
    require(resume_integration or not prior_starts,'PRIOR_ATTEMPTS_NO_SILENT_RESET')
    completed={x['label']:x for x in events if x.get('kind')=='BUILD_FINISH' and x.get('status')=='PASS'}
    require(not prior_starts or (len(prior_starts)==len(completed) and len({x['label'] for x in prior_starts})==len(prior_starts)),'FAILED_OR_UNKNOWN_BUILD_NO_RETRY')
    t=time.perf_counter();cpu=time.process_time();subprocesses=[];guard_consumers([x['descriptor'] for x in method['inputs'].values()],subprocesses)
    attempts=len(prior_starts);checks=[];subjects=[]
    def build(data,label,pairs=None):
        nonlocal attempts
        if label in completed:
            path=root/'builds'/(label+'.json');require(sha(path.read_bytes())==completed[label]['sha256'],'SAVED_BUILD_CORRUPT')
            out=read(path)
            for cut in out['cuts']:host_validate(data,cut)
            journal(root,dict(kind='SAVED_BUILD_REUSED_NO_NEW_ATTEMPT',label=label,sha256=completed[label]['sha256']))
            return out,completed[label]['cost']
        require(attempts<maximum_builds and time.perf_counter()-t<3600,'TOTAL_CPU_BUDGET');attempts+=1
        journal(root,dict(kind='BUILD_START',ordinal=attempts,label=label));wt=time.perf_counter();ct=time.process_time()
        try:
            out=core.build(data['nodes'],data['pairs'] if pairs is None else pairs,data['typed'],data['e']['constraints']['max_mass'])
            for cut in out['cuts']:host_validate(data,cut)
            cost=dict(wall_seconds=time.perf_counter()-wt,parent_process_cpu_seconds=time.process_time()-ct,merges=len(out['merges']))
            digest=publish(root/'builds'/(label+'.json'),out)
            journal(root,dict(kind='BUILD_FINISH',label=label,ordinal=attempts,status='PASS',sha256=digest,cost=cost))
            return out,cost
        except Exception as exc:
            journal(root,dict(kind='BUILD_FINISH',label=label,ordinal=attempts,status='FAILED',error=type(exc).__name__+': '+str(exc),wall_seconds=time.perf_counter()-wt,parent_process_cpu_seconds=time.process_time()-ct));raise
    # All primary P0s are bound and protected before any selection/evaluation.
    loaded={}; banks={}; seals={}; failures=[]
    for name in names:
        data=load(method['inputs'][name]['descriptor']); loaded[name]=data
        require(identity(data)=={k:v for k,v in method['inputs'][name].items() if k!='descriptor'},'INPUT_CHANGED')
        try:out,cost=build(data,name+'-PRIMARY')
        except Exception as exc:
            if not method.get('cohort_extension'):raise
            failure=dict(subject=name,stage='PRIMARY_BUILD',status='FAILED_NOT_PROVEN_INFEASIBLE',error=type(exc).__name__+': '+str(exc))
            failures.append(failure);journal(root,dict(kind='SUBJECT_FAILURE',**failure));continue
        banks[name]=out;seals[name]={}
        for cut in out['cuts']:
            key=f"{name}-K{cut['K']:02d}"; p0,binding=seal(data,cut,root/'candidates'/key,mh);seals[name][cut['K']]=(p0,binding)
            checks.append(dict(kind='ORIGINAL_VALIDATOR_AND_CONSUMER',subject=name,K=cut['K'],status='PASS',seal=binding,
                               exact_assignment=True,complete_TYPEs=len(cut['assignments']),constraints=data['e']['constraints']))
        print('SEALED',name,len(out['cuts']),flush=True)
    journal(root,dict(kind='ALL_PRIMARY_CUTS_SEALED_BEFORE_SELECTION_OR_SCORING',count=10*len(banks)))
    # Publish every eligible baseline before any subject enters optional work.
    from .baseline import publish_selected
    ready={name:publish_selected(root,name) for name in banks}
    for name in banks:
        data=loaded[name];bank=banks[name];primary=ready[name]['selection'];rows=[]
        for cut in bank['cuts']:
            key=f"{name}-K{cut['K']:02d}";p0,_=retained(root/'candidates'/key)
            metric=measure(data['ev'],p0['validated_state']['assignments'],state_id=p0['validated_state']['state_id'],condition=CONDITION,parent=p0['record_hash'])
            alt=independent(data['nodes'],data['pairs'],cut['assignments'])
            delta={m:abs(metric['metrics'][m]['value']-alt[m]) for m in PRIMARY}
            delta['modularity']=abs(cut['modularity']-alt['modularity'])
            require(max(delta.values())<=1e-12,'INDEPENDENT_SCORE_DISAGREEMENT')
            checks.append(dict(kind='INDEPENDENT_SCORE_CONSISTENCY',subject=name,K=cut['K'],status='PASS',absolute_differences=delta,independent=alt))
            rows.append(dict(label=key,candidate=True,accepted=True,partition_identity=cut['partition_identity'],modularity=cut['modularity'],
                             primary_support=alt,origin='CPU_STRUCTURAL',**metric))
        # Comparison records are read only after the complete bank has been sealed.
        rp=method['comparators'][name];require(file_id(rp['path'])=={k:rp[k] for k in ('bytes','sha256')},'REFERENCES_CHANGED')
        refs=read(rp['path']); require(refs['evidence_id']==data['ev']['evidence_id'],'REFERENCE_EVIDENCE')
        reference_rows=[dict(r['evaluation'],label=r['label'],reference=True,condition=r['condition'],
                             primary_support=independent(data['nodes'],data['pairs'],r['state']['assignments'])) for r in refs['records']]
        for row in reference_rows:
            diffs={m:abs(row['metrics'][m]['value']-row['primary_support'][m]) for m in PRIMARY}
            require(max(diffs.values())<=1e-12,'REFERENCE_SCORE_DISAGREEMENT')
            checks.append(dict(kind='REFERENCE_INDEPENDENT_CONSISTENCY',label=row['label'],status='PASS',absolute_differences=diffs))
        secondary=rival(rows);secondary['role']='SECONDARY_SELECTOR_DIAGNOSTIC';secondary['automatic_fallback']=False
        chosen=next(r for r in rows if r['K']==primary['K']);comparisons=[]
        for ref in reference_rows:
            same=next(r for r in rows if r['K']==ref['K'])
            for scope,left in (('REFERENCE_OWN_K',same),('PRIMARY_SELECTED',chosen)):
                c=comparison(left,ref);d=c.get('signed_delta_left_minus_right')
                c.update(scope=scope,within_practical_box=bool(d and d['SM']>=-.02 and d['Static_ICP']<=.05 and d['IFN']<=.5));comparisons.append(c)
        chosen_cut=next(c for c in bank['cuts'] if c['K']==primary['K'])
        repeats=[]
        for mode in ('EXACT_REPEAT','STORAGE_DISPLAY_REPEAT'):
            repeated=load(data['descriptor'],shuffled=mode=='STORAGE_DISPLAY_REPEAT')
            require(identity(repeated)==identity(data),'REPEAT_INPUT_IDENTITY')
            rb,cost=build(repeated,name+'-'+mode)
            require(raw(rb)==raw(bank) and core.select(rb['cuts'])==primary,'REPEAT_BANK_OR_SELECTION_CHANGED')
            check=dict(kind='REPRODUCTION',subject=name,mode=mode,status='PASS',bank_sha256=sha(raw(rb)),selection=primary,cost=cost,
                       mutated_representation='Full fact-record read order, directed pair order, TYPE axis and display handles' if mode=='STORAGE_DISPLAY_REPEAT' else 'None',canonical_IDs_unchanged=True)
            repeats.append(check);checks.append(check)
        ordered=sorted(data['pairs'],key=lambda p:sha((name+'|'+p[0]+'|'+p[1]).encode()))[:12];sens=[]
        for i,pair in enumerate(ordered,1):
            pairs=[p for p in data['pairs'] if p!=pair];sb,cost=build(data,f'{name}-SENSITIVITY-{i:02d}',pairs)
            pick=core.select(sb['cuts']);sc=next(c for c in sb['cuts'] if c['K']==pick['K']);fixed=next(c for c in sb['cuts'] if c['K']==primary['K'])
            record=dict(kind='SENSITIVITY',subject=name,ordinal=i,removed_directed_pair=pair,
                        pair_order_hash=sha((name+'|'+pair[0]+'|'+pair[1]).encode()),
                        status='PASS',scope='COUNTERFACTUAL_CONSTRUCTOR_ONLY; ORIGINAL_EXTERNAL_VIEW_NOT_SCORED',
                        selection=pick,delta_K=pick['K']-primary['K'],selected_disagreement=core.disagreement(chosen_cut['assignments'],sc['assignments']),
                        original_selected_K_disagreement=core.disagreement(chosen_cut['assignments'],fixed['assignments']),
                        build_sha256=sha(raw(sb)),cost=cost)
            sens.append(record);checks.append(record)
        subjects.append(dict(subject=name,primary=primary,secondary=secondary,rows=rows,reference_rows=reference_rows,
                             references=refs,comparisons=comparisons,within_any_practical_box=any(c['within_practical_box'] for c in comparisons if c['scope']=='PRIMARY_SELECTED'),
                             repeats=repeats,sensitivity=sens,witnesses=data['witnesses'],typed_audit=data['typed_audit']))
        print('MEASURED',name,'primary',primary['K'],'diagnostic',secondary['selected'],flush=True)
    expected_builds=sum(3+min(12,len(loaded[n]['pairs'])) for n in banks)+len(failures)
    require(attempts==expected_builds and attempts<=maximum_builds and len(subprocesses)==10*len(banks),'EXACT_BUILD_AND_CONSUMER_ACCOUNTING')
    before=read(root/'PRESERVATION_BEFORE.json');after={p:file_id(p) for p in before};require(before==after,'HISTORICAL_PRESERVATION_FAILURE')
    checks.append(dict(kind='PRESERVATION',status='PASS',files=len(before),binding_sha256=sha(raw(before)),all_ten=method['all_ten_preserved'],
                       prior_code_and_delivery_files_unchanged=True,active_input_members_reverified=True))
    result=dict(condition=CONDITION,status='CPU_EXPERIMENT_COMPLETE' if not failures else 'CPU_EXPERIMENT_PARTIAL',method_sha256=mh,subjects=subjects,checks=checks,failures=failures,
                accounting=dict(hierarchy_builds=attempts,primary_cuts=10*len(banks),external_new_cut_evaluations=10*len(banks),consumer_binds=len(subprocesses),
                                model_starts=0,R2_starts=0,R2_scans=0,solver_starts=0,parser_starts=0,
                                wall_seconds=time.perf_counter()-t,parent_process_cpu_seconds=time.process_time()-cpu,
                                child_process_cpu_seconds=None,child_cpu_note='Consumer subprocess CPU not exposed by receiver; included in wall time, not invented in parent CPU',
                                prior_integration_attempt=read(root/'INTEGRATION_AMENDMENT.json') if (root/'INTEGRATION_AMENDMENT.json').exists() else None,
                                permitted_subprocesses=subprocesses),automatic_promotion=False,advice='NOT_IMPLEMENTED')
    publish(root/'RESULT.json',result);journal(root,dict(kind='RUN_COMPLETE',accounting=result['accounting']))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('freeze','cohort-freeze','cohort-run','sensitivity-evaluate','sensitivity-recover','sensitivity-inspect','run','resume-integration','report','test'))
    p.add_argument('--root',type=Path,required=True);p.add_argument('--index',type=Path,default=REPO/'inputs/java10-index.json')
    p.add_argument('--task',type=Path,default=REPO/'_b6_core3_work/task')
    p.add_argument('--subjects',nargs='+');p.add_argument('--reuse-root',type=Path);p.add_argument('--reuse-archive',type=Path)
    a=p.parse_args()
    if a.command.startswith('cohort-') or a.command.startswith('sensitivity-'):
        from . import cohort
        if a.command=='cohort-freeze':cohort.freeze(a.root,a.index,a.task,a.subjects,a.reuse_root,a.reuse_archive)
        elif a.command=='cohort-run':run(a.root)
        else:
            diagnostic=cohort.sensitivity_evaluate(a.root,mode=a.command.removeprefix('sensitivity-'))
            print(raw(diagnostic).decode(),end='',flush=True)
            if diagnostic['status']=='INCOMPLETE':raise SystemExit(2)
        return
    if a.command=='freeze':freeze(a.root,a.index,a.task)
    elif a.command=='run':run(a.root)
    elif a.command=='resume-integration':run(a.root,resume_integration=True)
    elif a.command=='test':run_tests(a.root/'SYNTHETIC.json')
    else:
        from .report import report
        report(a.root)

if __name__=='__main__':main()
