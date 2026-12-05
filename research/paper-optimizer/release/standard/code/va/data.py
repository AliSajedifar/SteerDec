"""Accepted model decision -> real consumer -> sealed native P0 -> maintained R2."""
import copy,time
from pathlib import Path
from .common import ROOT,read,raw,sha,save,exact,require
from .receiver import invoke
from .policy import row_cap
ROLE='MODEL_P0'

def prepare(descriptor,study,init,spec,*,runtime_root=None):
    descriptor=Path(descriptor);d=read(descriptor);project=d['subject_id'];root=Path(study)/'prepared'
    require(init['status']=='SEALED' and init['P0'] is not None,'ONLY_ACCEPTED_MODEL_P0_CAN_BIND')
    decision=init['P0'];require(sha(raw(decision))==init['seal']['decision_sha256'],'MODEL_SEAL_MISMATCH')
    data=root/'pair_data'
    if (data/'CAMPAIGN.json').exists():
        m=read(data/'CAMPAIGN.json');require(m['run_spec']==spec and m['model_decision_sha256']==sha(raw(decision)),'PREPARED_RUN_BINDING_CHANGED');return m,root
    cfg=copy.deepcopy(read(descriptor.parent/d['roles']['context'])['configuration'])
    cfg.update(num_services=decision['chosen_k'],service_ids=[c['id'] for c in decision['catalog']['catalog']])
    if (root/'consumer/bind.json').exists():
        require(read(root/'consumer/configuration.json')==cfg and read(root/'consumer/assignment.json')==decision['assignment'],'SAVED_CONSUMER_ARGUMENTS_CHANGED')
        bound=read(root/'consumer/bind.json')
        require(read(root/'consumer/bind-receipt.json')['output_sha256']==sha((root/'consumer/bind.json').read_bytes()),'SAVED_CONSUMER_BYTES_CHANGED')
    else:bound,_=invoke(descriptor,root/'consumer','bind',runtime_root=runtime_root,configuration=cfg,assignment=decision['assignment'])
    snapshot=bound['snapshot'];state=snapshot['input']['original']['parent']
    from steerdec.pilot_replication import FORMULA_PROFILE
    from steerdec.v3_turbomq import fingerprint,canonical_json
    impl={n:sha((ROOT/'steerdec'/n).read_bytes()) for n in ['postrun_evaluation.py','pilot_replication.py','pilot_contracts.py']}
    view=copy.deepcopy(bound['metric_view']);view['coverage']={'enriched':view['coverage']}
    view.update(source_revision=d['scientific_binding'].get('commit'),source_binding=d['scientific_binding'],formula_profile=FORMULA_PROFILE,implementation=impl)
    components=read(descriptor.parent/d['roles']['components'])
    p0=dict(project=project,arm=ROLE,k=decision['chosen_k'],validated_state=state,validated_configuration=cfg,
        components={c['component_id']:dict(entity_ids=c['entity_ids'],entity_mass=c['entity_mass']) for c in components},
        catalog=decision['catalog']['catalog'],origin=decision['source'],lineage=dict(initializer_seal=init['seal'],
            descriptor_sha256=sha(descriptor.read_bytes()),raw_response_ordinal=decision['map_response_ordinal'],transformation=decision['transformation']))
    p0['record_hash']=fingerprint(p0);exact(data/'P0.jsonl',p0)
    exact(root/'P0_SEAL.json',dict(P0_sha256=sha(raw(p0)),model_decision_sha256=sha(raw(decision)),state_id=state['state_id']))
    a=dict(bound,project=project,arm='B4',snapshot=snapshot,metric_view=view)
    from steerdec.postrun_evaluation import EvaluationView,evaluate
    metricfile=data/'METRICS.jsonl'
    if not metricfile.exists():
        ev=EvaluationView(view['preparation_id'],canonical_json(cfg),tuple(map(tuple,view['calls'])),canonical_json(view['binding']),canonical_json(view['coverage']['enriched']))
        ob=evaluate(ev,state);q=snapshot['start']['parent_Q']
        from fractions import Fraction
        exact(metricfile,dict(project=project,role='B4',status='VALID',configuration=cfg,state=state,Q=dict(exact=q,decimal=float(Fraction(q))),
            observation=ob,metric_view_id=ev.identity,observation_id=fingerprint(dict(state=state,view=ev.identity,implementation=impl)),
            observed_at=time.time(),origin='POST_SEAL_FIXED_MODEL_P0',namespace='FRESH_B_MODEL_P0'))
    exact(data/'OBSERVATION_RECEIPT.json',dict(imported_dependencies={str(ROOT/'steerdec'/n):h for n,h in impl.items()},origin='OWNER_POST_SEAL'))
    exact(data/'BOUNDARY_SIDECAR.json',dict(projects={project:dict(status='NOT_APPLICABLE',reason='No optional authored boundary annotations in fresh model mode')}))
    member='pair_data/MODEL_P0.json';exact(root/member,a)
    inp=snapshot['input'];k=p0['k'];cap=row_cap(k)
    row=dict(project=project,arm='B4',arm_id=project+'--'+ROLE,member=member,sha256=sha((root/member).read_bytes()),k=k,
        state_id=state['state_id'],record_hash=p0['record_hash'],graph_payload_sha256=sha(raw({n:v for n,v in inp['weighted_graph'].items() if n not in ['configuration','old_evidence_sha256']})),
        directed_sha256=sha(raw({n:view[n] for n in ['calls','coverage','source_revision','source_binding','formula_profile','implementation']})),source_cards_sha256=sha(raw(inp['original']['source_cards'])))
    m=copy.deepcopy(read(ROOT/'pair_data/CAMPAIGN.json'))
    m.update(campaign=spec['run_id'],experiment=spec['condition'],comparison_role=ROLE,arms=[row],project_order=[project],
        subject=d['scientific_binding'],baseline_labels='Fresh model-owned Parser-B P0',
        lineage=dict(parser='B',initializer=decision['source'],input_id=d['preparation_id'],model_seal=init['seal']),
        descriptor_input_id=d['preparation_id'],model_decision_sha256=sha(raw(decision)),run_spec=spec,
        maintenance_stage_only=False,maximum_new_project_starts=45,P0_id=p0['record_hash'],
        r2_execution_authority=dict(scope='STEERDEC-FRESH-B-INTEGRATION-1',run_id=spec['run_id'],input_id=d['preparation_id'],single_arm=True),
        p0_sha256=sha((data/'P0.jsonl').read_bytes()),initial_metrics_sha256=sha(metricfile.read_bytes()),
        observation_receipt_sha256=sha((data/'OBSERVATION_RECEIPT.json').read_bytes()),boundary_sidecar_sha256=sha((data/'BOUNDARY_SIDECAR.json').read_bytes()),intended_root=str(Path(study)/'r2'))
    m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap);m['effective_profile']['candidate_rows']=cap
    for field in ('engine_sources','maintenance_sources','b6_sources'):
        m[field]={n:sha((ROOT/n).read_bytes()) for n in m[field]}
    # One authenticated code closure for the accepted arm; original mathematical
    # objects are unchanged. Explicit receiver/channel modules are bound as well.
    m['maintenance_sources'].update({p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in (ROOT/'va').glob('*.py')})
    for n in set(m['engine_sources'])|set(m['maintenance_sources'])|set(m['b6_sources']):
        target=root/n;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/n).read_bytes())
    (data/'R2_SETTINGS.json').write_bytes((ROOT/'pair_data/R2_SETTINGS.json').read_bytes())
    exact(data/'CAMPAIGN.json',m)
    return m,root
