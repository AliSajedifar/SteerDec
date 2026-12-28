"""New cold-P0 allowance and scheduling only; existing scientific engine retained."""
from pathlib import Path
from fractions import Fraction
from .vgr_evidence_policy import Schedule
from .weighted_representation import require
from .weighted_pair_export import sha
from .v3_turbomq import fingerprint
from .v3_journal import _decode

CAMPAIGN='steerdec-frozen-six-project-from-p0-seed1730-r1'
RELEASE='steerdec-evidence-first-frozen-r1'
ORDER=('Plants','FlowChat','AcmeAir','JPetStore','PetClinic-SpringFramework','DayTrader')

class SixProjectSchedule(Schedule):
    fresh_p0=True
    @property
    def total_commits(self): return 90
    def order(self,registered): return [n for n in ORDER if n in registered]
    def stages(self,project): return ('draft','refinement_1','refinement_2')
    def starts(self,project): return 45
    def limits(self,project): return {**super().limits(project),'total_commits':90}

SCHEDULE=SixProjectSchedule(CAMPAIGN,True,270,15,15)

from .weighted_representation import WeightedContract

def fresh_contract(info, *, campaign=CAMPAIGN):
    require(not info['attempts'] and not info['assessments'] and info['edits']==0 and len(info['states'])==1,'fresh_contract_cold_prefix')
    original=info['contract']
    info['contract']=WeightedContract(original.base,original.graph,enabled=True,fresh_campaign=campaign)
    return info

def scope_limit_stage(project,tables,info,r,stage_name,uses):
    """Called only after the unchanged memory builder validated then hit its cap."""
    from .vgr_assessment import available
    records=[(a,t) for a,t in available(project,tables,info,r['context']) if t['selected'] is None]
    sets={tuple(sorted(t['focus'])) for a,t in records}|{tuple(sorted(u.record['focus'])) for u in uses}
    require(len(sets)>10,'scope_stop_requires_complete_distinct_memory')
    s=dict(name=stage_name,status='SIZING',assessment=None,new_information=False,
        reservation_status='NOT_RESERVED',physical_starts=0,ordinary_schema_status='UNAVAILABLE',
        excluded_set_count=len(sets),preserved_exclusion_sets=[list(f) for f in sorted(sets)],
        historical_table_references=sorted({t['candidate_table_hash'] for a,t in records}),
        current_round_uses=[u.record for u in uses])
    incumbent=tables[r['incumbent_table']]['selected'] if r.get('incumbent_table') else None
    transitioned = native_scope(r, s, sets, incumbent)
    branch = 'RETAIN_COMMIT_THEN_NEW_PARENT' if incumbent else 'PROJECT_STOP'
    require(transitioned and s['status'] == 'NATIVE_SCOPE_LIMIT' and
            r.get('native_scope_branch') == branch and
            (incumbent or r.get('terminal_reason') == 'NATIVE_SCOPE_LIMIT'),
            'native_scope_transition_required')
    r['stages'].append(s)

def native_scope(round_record,stage,combined,incumbent):
    """The identical complete whole-set memory is counted before native conversion."""
    if len(combined)<=10: return False
    stage.update(status='NATIVE_SCOPE_LIMIT',metrics=dict(status='UNAVAILABLE',incremental_Q=None,movement_change=None),
        native_scope=dict(required_distinct_sets=len(combined),supported_sets=10,reserved=False,
            reason='Complete exclusion memory exceeds the frozen native capability; no certificate discarded.'))
    round_record['native_scope_branch']='RETAIN_COMMIT_THEN_NEW_PARENT' if incumbent else 'PROJECT_STOP'
    if not incumbent: round_record['terminal_reason']='NATIVE_SCOPE_LIMIT'
    return True

def recover_unissued(bundle,root,state,tables,save):
    """Finalize interrupted rounds once; resume only remaining unreserved work.

    No stage with any acknowledged reservation is sent again. Existing global
    integrity/provider/native stops remain global. An explicit subsequent Run all
    after an interrupt can proceed to other READY projects in this same allowance.
    """
    from .verifier_refinement import current_info,finalize
    for name in list(state['projects']):
        p=state['projects'][name]  # A prior finalization replaced the published project mapping.
        if not p['rounds'] or p['rounds'][-1]['status']!='OPEN': continue
        r=p['rounds'][-1];r.pop('_clock',None)
        stages=r['stages']
        if r.get('unissued_continuation'):
            # The separately authenticated continuation can finish this exact
            # round. Never reissue a stage with a durable reservation.
            completed=[s for s in stages if s.get('assessment') and s['status']=='COMPLETE']
            other=[s for s in stages if s not in completed]
            if completed and all(s.get('reservation_status')=='NOT_RESERVED' and not s.get('physical_starts')
                                 and s['status']=='SIZING' for s in other):
                r['stages']=completed
                p['status']='READY';save();continue
        if not any(s.get('reservation_status')=='RESERVED' for s in stages):
            # Last checkpoint precedes every dispatch reservation, so this round
            # can be constructed again with the same logical identity.
            p['rounds'].pop();p['status']='READY';save();continue
        ambiguous=False
        for s in stages:
            s.pop('_clock',None)
            if s['status'] in ('RESERVED','SCANNING','CANCELLED_UNKNOWN'):
                ambiguous=True;s['status']='AMBIGUOUS_NOT_REISSUED'
        if ambiguous or r.get('terminal_reason')=='CANCELLED':
            r['terminal_reason']='RECOVERED_NO_REDISPATCH'
        try:
            finalize(root,state,name,current_info(bundle,name,p,tables),tables,save)
        except (ValueError,KeyError,TypeError) as exc:
            p=state['projects'][name];r=p['rounds'][-1]
            require(r['status']!='FINALIZED','VGR_recovery_error_after_publication')
            r['integrity_error']=type(exc).__name__+': '+str(exc);r['status']='BLOCKED_INTEGRITY'
            p['status']='INTEGRITY_ERROR';state['stop']='INTEGRITY_ERROR';save();return
    if state.get('stop') in ('CANCELLED','FINALIZATION_PENDING'):
        state.setdefault('recovery_history',[]).append(dict(prior_stop=state['stop'],policy='No ambiguous stage replay; remaining READY work only.'))
        state['stop']=None;save()

def load_bundle(path,raw,manifest, *, campaign=CAMPAIGN, release=RELEASE):
    from .medium_capacity import MODEL_DIGEST
    from .vgr_import import restore
    from .pilot_proposals import state_dict
    require(set(raw)==set(manifest['files']),'frozen_manifest_members')
    for n,b in raw.items(): require(manifest['files'][n]==dict(bytes=len(b),sha256=sha(b)),'frozen_member:'+n)
    meta=_decode(raw['bundle.json']);settings=_decode(raw['RUN_SETTINGS.json'])
    require(meta['campaign_id']==settings['campaign_id']==manifest['schema']==campaign,'frozen_campaign')
    require(meta['release_id']==settings['release_id']==release and meta['default_enabled'] is True,'frozen_release')
    require(meta['schedule']==settings['project_order']==settings['live_projects']==list(ORDER),'frozen_all_six_active')
    require(meta['model_digest']==MODEL_DIGEST and meta['max_generation_starts']==270,'frozen_provider')
    require(settings['provider']['options']==dict(temperature=.2,seed=1730,num_ctx=32768,num_predict=2048),'frozen_options')
    require(settings['limits']==dict(rounds_per_project=15,stages_per_round=['draft','refinement_1','refinement_2_conditional'],
        starts_per_project=45,scan_entries_per_project=45,commits_per_project=15,component_movements_per_project=15,
        total_starts=270,total_scan_entries=270,total_commits=90,additional_quality_retries=0,native_set_limit=10),'frozen_limits')
    require(sha(raw['RUN_SETTINGS.json'])==meta['settings_sha256'],'frozen_settings')
    require(set(meta['snapshots'])==set(meta['metric_views'])==set(ORDER),'frozen_inputs')
    require(not any(n.startswith(('historical_tables/','closed_predecessor/')) for n in raw),'cold_result_memory')
    root=Path(__file__).resolve().parents[1]
    for n,h in meta['source_binding']['files'].items():
        require(sha((root/n).read_bytes())==h==sha(raw['source/'+n]),'frozen_runtime:'+n)
    starts=_decode(raw['FROZEN_STARTS.json']);starts={p['project']:p for p in starts['projects']}
    snapshots={};views={}
    for n in ORDER:
        b=raw['snapshots/'+n+'.json'];require(sha(b)==meta['snapshots'][n],'frozen_snapshot:'+n)
        s=_decode(b);require(set(s)=={'project','input','start','own_records','assignments'},'cold_snapshot_schema')
        require(s['own_records']==[] and set(s['assignments'])=={starts[n]['starting_state']['state_id']},'cold_prefix')
        info=restore(s,{})
        require(info['edits']==0 and not info['attempts'] and not info['assessments'] and len(info['states'])==1,'cold_counters')
        require(state_dict(info['state'])==starts[n]['starting_state'],'exact_original_P0')
        require(s['input']['weighted_graph']==starts[n]['graph'],'exact_original_graph')
        require(info['contract'].progress_order(info['state'])==Fraction(starts[n]['initial_Q_recorded']),'exact_P0_Q')
        snapshots[n]=s
        vb=raw['evaluation/'+n+'/view.json'];require(sha(vb)==meta['metric_views'][n],'frozen_view:'+n)
        views[n]=_decode(vb)
        require(views[n]['preparation_id']==info['p0'].preparation_id and views[n]['configuration']==s['input']['original']['context']['configuration'],'frozen_view_universe')
    return dict(settings=settings,snapshots=snapshots,tables={},table_provenance={},predecessor_evidence={},
        native_capability=_decode(raw['NATIVE_CAPABILITY.json']),roster=_decode(raw['ROSTER.json']),
        metric_views=views,report_inputs={n:b for n,b in raw.items() if n.startswith(('evaluation/','freeze/','checks/'))},
        source_binding=meta['source_binding'],binding=dict(campaign=campaign,input_sha256=sha(Path(path).read_bytes()),metadata_sha256=fingerprint(meta)))
