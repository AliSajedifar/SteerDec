"""Detached saved-P0 evaluation, after every scheduled cell has closed."""
from pathlib import Path
from va.common import read,raw,sha,save,require,ROOT

PRIMARY=('SM','Static_ICP','IFN')
DIRECTIONS=(1,-1,-1)

def primary_support(ev,assignments,result):
    owners={r['entity_id']:r['service_id'] for r in assignments};pairs=[(a,b,n) for a,b,n in ev['graph']['positive_pairs'] if a!=b and n>0]
    sm=result['metrics']['SM']['support'];icp=result['metrics']['Static_ICP']['support'];ifn=result['metrics']['IFN']['support']
    return dict(SM=dict(intra=sm.get('intra_mean'),ordered_inter=sm.get('ordered_inter_mean'),blocks=sm.get('blocks')),
        Static_ICP=dict(B=icp.get('boundary_weight'),T=icp.get('total_weight'),boundary_pairs=icp.get('boundary_pair_count'),total_pairs=icp.get('positive_distinct_pair_count'),
            boundary_sites=sum(n for a,b,n in pairs if owners[a]!=owners[b]),total_sites=sum(n for a,b,n in pairs),count_mode='CALLSITE_TARGET_ENTITY; nonself directed TYPE pairs'),
        IFN=dict(R=ifn.get('provider_incidence_count'),K=result['K'],per_service_provider_counts=ifn.get('provider_counts')),
        TYPE_service_sizes=sm.get('service_sizes'),coverage=result['coverage'])

def comparison(a,b):
    result=dict(left=a['label'],right=b['label'],K_relation='SAME_K' if a.get('K')==b.get('K') and a.get('K') is not None else 'CROSS_K' if a.get('K') is not None and b.get('K') is not None else 'UNAVAILABLE',tolerance=1e-12,primary=list(PRIMARY))
    if any(x['metrics'][k]['status']!='VALUE' for x in (a,b) for k in PRIMARY):return dict(result,classification='UNAVAILABLE',reason='METRIC_LOCAL_MISSINGNESS')
    delta={k:a['metrics'][k]['value']-b['metrics'][k]['value'] for k in PRIMARY};sign=[0 if abs(delta[k])<=1e-12 else 1 if delta[k]*d>0 else -1 for k,d in zip(PRIMARY,DIRECTIONS)]
    label='EQUAL' if not any(sign) else 'DOMINATES' if all(s>=0 for s in sign) else 'DOMINATED' if all(s<=0 for s in sign) else 'TRADE_OFF'
    return dict(result,classification=label,signed_delta_left_minus_right=delta)

def partition_key(rows):
    groups={}
    for r in rows:groups.setdefault(r['service_id'],[]).append(r['entity_id'])
    return sorted(sorted(v) for v in groups.values())

def evaluate(root,plan):
    from va.report import archive_members
    from va.external_eval import evidence,measure,COLS,code_closure
    from mono2micro_eval.contracts import outcome
    from va.joint_audit import observe
    root=Path(root);state=read(root/'BATCH.json')
    require(state['status']=='COMPLETE' and len(state['cells'])==6 and all(x['status']=='FINISHED' for x in state['cells'].values()),'BOUNDARY_ALL_CELLS_CLOSE_BEFORE_EVALUATION')
    closure={**code_closure(),'va_b6/evaluate.py':sha(Path(__file__).read_bytes()),'va/joint_audit.py':sha((ROOT/'va/joint_audit.py').read_bytes())}
    path=root/'EVALUATION.json';parents={k:v['result_sha256'] for k,v in state['cells'].items()}
    if path.exists():
        old=read(path);require(old['parents']==parents and old['code_closure']==closure,'BOUNDARY_SAVED_EVALUATION_IDENTITY');return old
    subjects=[]
    for s in plan['subjects']:
        name=s['subject'];refs=read(root/'_bindings'/(name+'-references.json'));require(sha(raw(refs))==s['references']['sha256'],'BOUNDARY_REFERENCE_SAVED_BYTES')
        rows=[];bindings=[];ev=None;partitions={};observations={}
        for arm in ('D','P'):
            key=name+'-'+arm;body,audit=archive_members(root/'_results'/key/'va_result.zip')
            states=[__import__('json').loads(x) for x in body['STATES.jsonl'].splitlines()];p0=next((x['record'] for x in states if x['record_type']=='SEALED_NATIVE_MODEL_P0'),None)
            init=next(x['record'] for x in states if x['record_type']=='INITIALIZER_STATE')
            label=key
            if p0 is None or (init.get('P0') or {}).get('source')=='SCRIPTED_PROVIDER_FIXTURE':
                reason='NO_ACCEPTED_P0' if p0 is None else 'SCRIPTED_FIXTURE_NOT_SCORED'
                rows.append(dict(label=label,arm=arm,evaluation_status='UNAVAILABLE',method_status=audit['state']['status'],K=init.get('chosen_k'),metrics={k:outcome('UNAVAILABLE',reason) for k in COLS}));continue
            try:
                if ev is None:ev=evidence(ROOT/s['descriptor_member'])
                require(ev['evidence_id']==refs['evidence_id'],'BOUNDARY_COMPARATOR_SAME_EVIDENCE')
                v=p0['validated_state'];partitions[arm]=v['assignments']
                metric=measure(ev,v['assignments'],state_id=v['state_id'],condition=plan['condition']+'/'+arm,parent=parents[key])
                metric['primary_support']=primary_support(ev,v['assignments'],metric)
                rows.append(dict(label=label,arm=arm,evaluation_status='EXECUTED',method_status=audit['state']['status'],**metric));bindings.append(dict(arm=arm,record_hash=p0['record_hash'],state_id=v['state_id'],catalog=p0['catalog'],assignments=v['assignments']))
                a=observe(root/key,dict(evidence=ev));e=read(root/key/'initializer/evidence.json');owners=init['P0']['owners']
                a['nested_placements']=[dict(n,child_owner=owners[n['child']],parent_owner=owners[n['parent']],interpretation='Declared nesting; no mandatory co-location') for n in e['appendix']['N']]
                a['mixed_body_supplement_homes']=[dict(TYPE=h,owner=owners[h],source=e['witnesses'][h],shown_bodies=[x for x in e['appendix']['X']['bodies'] if x['TYPE']==h],judgment='Mixed-behavior review cue; principal-home/absorbed-role rationale remains a model claim') for h in e['appendix']['X']['selected_TYPEs']]
                observations[arm]=a
            except Exception as exc:
                # Preserve metric-local kernel results where available; an external
                # bridge failure supplies no manufactured numerical baseline.
                if not any(r['label']==label for r in rows):rows.append(dict(label=label,arm=arm,evaluation_status='UNAVAILABLE',method_status=audit['state']['status'],K=init.get('chosen_k'),metrics={k:outcome('UNAVAILABLE','POST_SEAL_EVALUATION_FAILURE',support=dict(detail=str(exc))) for k in COLS}))
                observations[arm]=dict(status='UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
        reference_rows=[dict(r['evaluation'],label=r['label'],reference=True) for r in refs['records']]
        comparisons=[comparison(rows[1],rows[0])]+[comparison(x,r) for x in rows for r in reference_rows]
        equal=partition_key(partitions['D'])==partition_key(partitions['P']) if set(partitions)=={'D','P'} else None
        subjects.append(dict(subject=name,rows=rows+reference_rows,comparisons=comparisons,predesignated_references=refs,exact_P0s=bindings,boundary_observations=observations,
            partition_equal_up_to_labels=equal,decision='If equal partitions have no material source-supported responsibility difference, prefer D for one fewer ordinary call. Semantic equivalence is not automatically certified. Mixed primary results remain nondominated trade-offs; no automatic rerun or winner.',
            primary=list(PRIMARY),background_metrics='Retained only, never gates or selectors',source_accuracy='NO_ARCHITECTURAL_GOLD_OR_PERCENTAGE'))
    result=dict(version='boundary-six-cell-post-seal-evaluation-v1',status='POST_RUN_SAVED_P0_ONLY',parents=parents,code_closure=closure,subjects=subjects,all_cells_closed_at=state['all_cells_closed_at'],automatic_followup=False,R2_starts=0)
    save(path,result);return result
