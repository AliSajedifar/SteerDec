"""Import one immutable CPU_STRUCTURAL P0 through the real B consumer."""
import copy
from pathlib import Path
from fractions import Fraction
from va.common import ROOT,read,raw,sha,exact,require
from va.receiver import invoke
from .contract import packet,row_cap

def prepare(descriptor,study,spec,*,runtime_root=None):
    descriptor=Path(descriptor);d=read(descriptor);project=d['subject_id'];pack=packet(project);p0=pack['P0']
    require(p0['k']==spec['fixed_k'] and sha(raw(p0))==spec['P0_sha256'],'PREPARE_FIXED_STRUCTURAL_P0')
    root=Path(study)/'prepared';data=root/'pair_data'
    if (data/'CAMPAIGN.json').exists():
        m=read(data/'CAMPAIGN.json');require(m['run_spec']==spec and (data/'P0.jsonl').read_bytes()==raw(p0),'SAVED_STRUCTURAL_PREPARATION_CHANGED');return m,root
    cfg=p0['validated_configuration'];assignment=p0['validated_state']['assignments']
    if (root/'consumer/bind.json').exists():
        require(read(root/'consumer/configuration.json')==cfg and read(root/'consumer/assignment.json')==assignment,'SAVED_CONSUMER_ARGUMENTS_CHANGED')
        require(read(root/'consumer/bind-receipt.json')['output_sha256']==sha((root/'consumer/bind.json').read_bytes()),'SAVED_CONSUMER_BYTES_CHANGED')
        bound=read(root/'consumer/bind.json')
    else:bound,_=invoke(descriptor,root/'consumer','bind',runtime_root=runtime_root,configuration=cfg,assignment=assignment)
    snapshot=bound['snapshot'];state=snapshot['input']['original']['parent'];require(state==p0['validated_state'],'REAL_CONSUMER_EXACT_SAVED_STATE')
    from steerdec.pilot_replication import FORMULA_PROFILE
    impl={n:sha((ROOT/'steerdec'/n).read_bytes()) for n in ('postrun_evaluation.py','pilot_replication.py','pilot_contracts.py')}
    view=copy.deepcopy(bound['metric_view']);view['coverage']={'enriched':view['coverage']}
    view.update(source_revision=d['scientific_binding'].get('commit'),source_binding=d['scientific_binding'],formula_profile=FORMULA_PROFILE,implementation=impl)
    exact(data/'P0.jsonl',p0);exact(root/'P0_SEAL.json',dict(P0_sha256=spec['P0_sha256'],state_id=state['state_id'],origin='CPU_STRUCTURAL',source_archive_sha256=pack['source_archive_sha256']))
    q=snapshot['start']['parent_Q']
    # This is an imported-state Q receipt, not a renamed legacy or external metric.
    exact(data/'METRICS.jsonl',dict(project=project,role='B4',status='VALID',configuration=cfg,state=state,
        Q=dict(exact=q,decimal=float(Fraction(q))),observation=None,origin='IMPORTED_CPU_STRUCTURAL_P0_Q_ONLY',namespace='STRUCTURAL_IMPORT'))
    exact(data/'EXTERNAL_P0.json',pack['cached_external_evaluation'])
    exact(data/'OBSERVATION_RECEIPT.json',dict(origin='BOUND_SAVED_STRUCTURAL_EXTERNAL_RECORD',legacy_scoring=False,
        external_evaluation_id=pack['cached_external_evaluation']['evaluation_id'],imported_dependencies={str(ROOT/'steerdec'/n):h for n,h in impl.items()}))
    exact(data/'BOUNDARY_SIDECAR.json',dict(projects={project:dict(status='NOT_APPLICABLE',reason='Source concerns retained in detached structural provenance, never model advice')}))
    member='pair_data/STRUCTURAL_P0.json';exact(root/member,dict(bound,project=project,arm='B4',snapshot=snapshot,metric_view=view))
    inp=snapshot['input'];k=p0['k'];cap=row_cap(k)
    row=dict(project=project,arm='B4',arm_id=project+'--CPU_STRUCTURAL',member=member,sha256=sha((root/member).read_bytes()),k=k,
        state_id=state['state_id'],record_hash=p0['record_hash'],graph_payload_sha256=sha(raw({n:v for n,v in inp['weighted_graph'].items() if n not in ('configuration','old_evidence_sha256')})),
        directed_sha256=sha(raw({n:view[n] for n in ('calls','coverage','source_revision','source_binding','formula_profile','implementation')})),source_cards_sha256=sha(raw(inp['original']['source_cards'])))
    m=copy.deepcopy(read(ROOT/'pair_data/CAMPAIGN.json'))
    m.update(campaign=spec['run_id'],experiment=spec['condition'],comparison_role='CPU_STRUCTURAL',arms=[row],project_order=[project],
        subject=d['scientific_binding'],baseline_labels='Exact saved VA-B6-STRUCT-CORE-1 MOD_PEAK P0',
        lineage=dict(parser='B',P0_origin='CPU_STRUCTURAL',input_id=d['preparation_id'],source_archive_sha256=pack['source_archive_sha256'],new_baseline_construction=0,initializer_calls=0),
        descriptor_input_id=d['preparation_id'],run_spec=spec,maintenance_stage_only=False,maximum_new_project_starts=45,P0_id=p0['record_hash'],
        r2_execution_authority=dict(scope='STEERDEC-FRESH-B-INTEGRATION-1',run_id=spec['run_id'],input_id=d['preparation_id'],single_arm=True),
        p0_sha256=sha((data/'P0.jsonl').read_bytes()),initial_metrics_sha256=sha((data/'METRICS.jsonl').read_bytes()),
        observation_receipt_sha256=sha((data/'OBSERVATION_RECEIPT.json').read_bytes()),boundary_sidecar_sha256=sha((data/'BOUNDARY_SIDECAR.json').read_bytes()),intended_root=str(Path(study)/'r2'))
    m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap);m['effective_profile']['candidate_rows']=cap
    for field in ('engine_sources','maintenance_sources','b6_sources'):m[field]={n:sha((ROOT/n).read_bytes()) for n in m[field]}
    for package in ('va','va_core_r2'):
        m['maintenance_sources'].update({p.relative_to(ROOT).as_posix():sha(p.read_bytes()) for p in (ROOT/package).glob('*.py')})
    for n in set(m['engine_sources'])|set(m['maintenance_sources'])|set(m['b6_sources']):
        target=root/n;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/n).read_bytes())
    (data/'R2_SETTINGS.json').write_bytes((ROOT/'pair_data/R2_SETTINGS.json').read_bytes());exact(data/'CAMPAIGN.json',m)
    return m,root
