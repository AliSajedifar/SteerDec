"""Data-only entry to original frozen R2; no initializer or reporting imports."""
from copy import deepcopy
from .common import ROOT,read,sha,require
from steerdec.v3_turbomq import fingerprint
from steerdec.vgr_import import restore,project_state
from steerdec.pilot_proposals import state_dict

def campaign(source=ROOT,*,code_source=None):
    m=read(source/'pair_data/CAMPAIGN.json')
    code_source=source if code_source is None else code_source
    if code_source!=source and m.get('live_adapter')=='P3_BASELINE_MAKER_LIVE_V1':
        from performance_p3.adapter import validate_authority
        validate_authority(m,source)
    elif code_source!=source and m.get('live_adapter')=='TASK66_BASELINE_MAKER_LIVE_V1':
        from task66.adapter import validate_authority
        validate_authority(m,source)
    elif code_source!=source and m.get('live_adapter')=='TASK43_SEALED_B6_LIVE_V1':
        from .campaign43 import validate_authority
        validate_authority(m,source)
    else:
        require(code_source==source or (m.get('maintenance_stage_only') is True and m.get('data_only_adapter')=='SEALED_B6_DATA_ONLY_V1'),'EXTERNAL_CODE_ROOT_DATA_ONLY')
    for p,h in m['engine_sources'].items():require(sha((code_source/p).read_bytes())==h,'Frozen engine changed: '+p)
    require(m.get('engineering_revision')=='B4-PIPELINE-FIX-1' and bool(m.get('maintenance_sources')),'Maintenance source binding required')
    for p,h in m['maintenance_sources'].items():require(sha((code_source/p).read_bytes())==h,'Maintenance source changed: '+p)
    require(sha((source/'pair_data/P0.jsonl').read_bytes())==m['p0_sha256'],'Frozen P0 bytes changed')
    # Bind annotation bytes only. No annotation content enters load/dispatch.
    require(sha((source/'pair_data/BOUNDARY_SIDECAR.json').read_bytes())==m['boundary_sidecar_sha256'],'Sidecar identity changed')
    for p,h in m['b6_sources'].items():require(sha((code_source/p).read_bytes())==h,'B6 source changed: '+p)
    from .baseline import check_manifest
    check_manifest(m,source)
    return m

def load_arm(m,row,source=ROOT,*,data_only=False):
    require(not m.get('maintenance_stage_only') or data_only,'MAINTENANCE_STAGE_ONLY_NO_DISPATCH')
    if data_only:
        require(m.get('maintenance_stage_only') is True and m.get('data_only_adapter')=='SEALED_B6_DATA_ONLY_V1'
                and m.get('r2_execution_authority') is None,'EXPLICIT_SEALED_DATA_ONLY')
    from steerdec.search_profile import require_binding,capacity,movements,starts,focus_count
    profile=require_binding(m.get('search_profile'))
    from hashlib import sha256
    import json
    digest=lambda x:sha256((json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()).hexdigest()
    data=(source/row['member']).read_bytes();require(sha(data)==row['sha256'],'Arm input bytes changed')
    a=read(source/row['member']);snapshot=a['snapshot'];info=restore(snapshot,{})
    p=project_state(snapshot,{});c=info['contract'];state=state_dict(info['state']);inp=snapshot['input']
    require(state['state_id']==row['state_id'] and state==inp['original']['parent'],'Exact frozen parent required')
    require(c.graph.config.k==row['k'],'Frozen k changed')
    require(c.fresh_campaign==m['engine_mode'] and c.commit_limit==c.edit_budget==movements() and c.scan_limit==capacity(row['k']) and c.to_dict()['focus_count']==focus_count(),'Frozen R2 mechanics changed')
    require(len(p['states'])==1 and not p['rounds'] and not p['assessments'] and all(p[k]==0 for k in ['edits','new_starts','fresh_scans','commits','inherited_movements','inherited_attempts','inherited_history_events','inherited_revisions']),'Cold start required')
    require(c.hard_valid(info['state']) and c.guard(info['state']),'Original hard validity')
    require(digest({k:v for k,v in inp['weighted_graph'].items() if k not in ['configuration','old_evidence_sha256']})==row['graph_payload_sha256'],'Weighted graph payload changed')
    require(digest({k:a['metric_view'][k] for k in ['calls','coverage','source_revision','source_binding','formula_profile','implementation']})==row['directed_sha256'],'Directed view changed')
    require(digest(inp['original']['source_cards'])==row['source_cards_sha256'],'Source cards changed')
    from .baseline import records,observation
    saved=next(r for r in records(source) if r['project']==row['project'])
    require(state==saved['validated_state'] and inp['original']['context']['configuration']==saved['validated_configuration'],'B6 sealed exact owner/configuration')
    initial=observation(m,row,a,source)
    require(initial['Q']['exact']==p['imported_Q'],'B6 sealed initial Q')
    from .subject import install_schedule
    if not data_only:install_schedule(m)
    settings=read(source/'pair_data/R2_SETTINGS.json');settings.update(campaign_id=m['engine_mode'],project_order=[row['project']])
    binding=dict(campaign=m['engine_mode'],outer_campaign=m['campaign'],arm_id=row['arm_id'],arm_input_sha256=row['sha256'],outer_manifest_sha256=fingerprint(m))
    if 'request_contract' in m.get('run_spec',{}):
        from va.request_contract import validate_spec
        validate_spec(m['run_spec'])
        settings['request_contract']=binding['request_contract']=m['run_spec']['request_contract']
    if profile is not None:settings['search_profile']=binding['search_profile']=profile.record()
    bundle=dict(settings=settings,binding=binding,snapshots={row['project']:snapshot},tables={},metric_views={row['project']:a['metric_view']},roster={'projects':[]})
    from steerdec.vgr_evidence_policy import schedule
    if data_only:
        from .subject import DescriptorSchedule
        policy=DescriptorSchedule(m['engine_mode'],True,45,15,15)
        object.__setattr__(policy,'selected_projects',[row['project']])
        bundle['binding']['data_only']=True
    else:policy=schedule(bundle)
    require(policy.rounds==policy.commits==movements() and policy.starts(row['project'])==starts() and policy.stages(row['project'])==('draft','refinement_1','refinement_2'),'Original round/stage limits changed')
    receipt=dict(kind='COLD_IMPORT',arm_id=row['arm_id'],status='PASS',state_id=state['state_id'],k=row['k'],entity_count=len(state['assignments']),component_count=len(c.graph.config.components),
        exact_assignments_sha256=fingerprint(state['assignments']),original_arm_binding=snapshot['start']['original_arm_binding'],restored_contract_hash=c.contract_hash,
        Q_fixed_state_verification=p['imported_Q'],budgets=m['budgets'],zero_used=True,whole_components=True,graph_directed_constraints_checked=True,fqn_initializer_calls=0,
        original_validator=True,source_cards_sha256=row['source_cards_sha256'],arm_input_sha256=row['sha256'],actual_schedule_limits=policy.limits(row['project']))
    return bundle,receipt
