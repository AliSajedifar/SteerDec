"""Standard-library saved-observation display; never evaluates a state/domain."""
import csv,io,json,math,zipfile
from collections import Counter
from pathlib import Path
from va.common import read,raw,sha,require,decode
from va.report import archive_members,csv_read,csv_write,count
from va.codec import read_outer

def scalar(value):
    return value if type(value) in (int,float) and math.isfinite(value) else None

def shared_completion_failure(completion):
    # Preserve the maintained provider's terminal/nonterminal distinction:
    # refusal/truncation is a paid subject result, not a new retry or automatically
    # a shared runtime failure. Unclassified unusable work remains unsafe.
    return bool(completion.get('terminal_failure') is True or completion.get('identity_failure') or
        str(completion.get('input_integrity_status','')).startswith('failed_') or
        completion.get('usable') is False and completion.get('terminal_failure') is not False)

def child_summary(path,subject):
    body,audit=archive_members(path);spec=subject['run_spec']
    state=audit.get('state',{});require(state.get('spec')==spec,'CHILD_ARCHIVE_RUN_SPEC')
    counts=audit['counts'];initial=count(counts.get('initializer_starts'));r2=count(counts.get('R2_starts'));total=count(counts.get('total_starts'))
    require(initial is None or initial<=spec['initializer_starts'],'CHILD_INITIALIZER_BUDGET')
    require(r2 is None or r2<=spec['R2_starts'],'CHILD_R2_BUDGET')
    require(total==(initial+r2 if initial is not None and r2 is not None else None),'CHILD_TOTAL_ACCOUNTING')
    states=[decode(line) for line in body['STATES.jsonl'].splitlines()]
    init=next((s['record'] for s in states if s.get('record_type')=='INITIALIZER_STATE'),{})
    evidence=next((s['record'] for s in states if s.get('record_type')=='MODEL_EVIDENCE_AND_EXPOSURE'),{})
    p0=next((s['record'] for s in states if s.get('record_type') in ('SEALED_NATIVE_MODEL_P0','SEALED_NATIVE_STRUCTURAL_P0')),None)
    records=csv_read(body['RESULTS.csv']);require(len(records)==1,'ONE_CHILD_SUMMARY')
    observation=dict(records[0]);ref=observation.get('details_ref')
    if ref:
        require(ref.startswith('STATES.jsonl#'),'SUMMARY_REFERENCE')
        detail=states[int(ref.split('#')[1])]
        require(detail['record_type']=='SUMMARY_DETAILS' and detail['scope']=='RESULTS','SUMMARY_REFERENCE_SCOPE')
        observation.update(detail['record'])
    before=next((s['record'] for s in states if s.get('record_type')=='INITIAL_FIXED_STATE_METRICS'),{})
    row=dict(subject=subject['subject'],input_id=spec['input_id'],atoms=subject['atoms'],status=state.get('status','UNKNOWN'),
        initializer_status=init.get('status',audit.get('initializer_status')),k=init.get('chosen_k'),candidate_k=init.get('candidate_k'),
        valid_P0=audit.get('accepted_P0',False),end_status=observation.get('status'),failure=state.get('failure') or init.get('failure'),
        initializer_starts=initial,R2_starts=r2,total_starts=total,known_total_lower_bound=count(counts.get('known_total_lower_bound')),
        scientifically_closed=observation.get('scientifically_closed'),commits=count(observation.get('commits')),movements=count(observation.get('movements')),
        rounds=count(observation.get('rounds')),scan_entries=count(observation.get('scan_entries')),result_sha256=sha(Path(path).read_bytes()))
    metric_status={}
    for side,prefix in [('initial','initial'),('final','endpoint')]:
        q=observation.get(prefix+'_Q',before.get('Q') if side=='initial' else None)
        row[side+'_Q']=scalar(q.get('decimal')) if isinstance(q,dict) else None
        row[side+'_Q_exact']=q.get('exact') if isinstance(q,dict) else None
        for name in ('SM','ICP','IFN','NED'):
            value=observation.get(side+'_'+name,(before.get('observation') or {}).get(name) if side=='initial' else None)
            row[side+'_'+name]=scalar(value.get('value')) if isinstance(value,dict) and value.get('status')=='available' else None
            metric_status[side+'_'+name]=value.get('status','UNAVAILABLE') if isinstance(value,dict) else 'UNAVAILABLE'
    native_states=[s['record'] for s in states if s.get('record_type')=='R2_STATE' and s['record'].get('kind') in ('INITIAL_STATE','COMMITTED_STATE')]
    endpoint=next((s['state'] for s in reversed(native_states) if s.get('retained_endpoint') and s.get('endpoint_available')),None)
    def sizes(state):return Counter(a['service_id'] for a in state['assignments']) if state else None
    initial_sizes=sizes(p0['validated_state']) if p0 else None;final_sizes=sizes(endpoint)
    catalog=[]
    for service in (p0 or {}).get('catalog',[]):
        sid=service['id'];catalog.append(dict(service,initial_members=initial_sizes[sid],final_members=final_sizes[sid] if final_sizes is not None else None))
    row['initial_sizes']='/'.join(str(x['initial_members']) for x in catalog) if catalog else None
    row['final_sizes']='/'.join(str(x['final_members']) for x in catalog) if catalog and final_sizes is not None else None
    calls=read_outer(body['CALLS.jsonl']);focus=set();sets=set();stops=[];completion_usage=[];shared=bool(state.get('provisioning_failure') or state.get('cleanup_error'))
    exposed=omitted=unknown_exposure=0
    for call in calls:
        record=call['record'];receipt=record.get('receipt',{})
        assessment=receipt.get('assessment') or {};operands=assessment.get('focus')
        if operands:focus.update(operands);sets.add(tuple(sorted(operands)))
        native=receipt.get('native_scope')
        if native:stops.append(dict(round=record.get('round'),stage=record.get('stage'),status=receipt.get('status'),**native))
        completion=record.get('completion')
        if isinstance(completion,str):completion=decode(completion)
        if isinstance(completion,dict):
            if shared_completion_failure(completion):shared=True
            usage=completion.get('usage') or {};seconds=usage.get('total_duration')
            completion_usage.append(dict(kind=call['kind'],input=scalar(usage.get('prompt_eval_count',usage.get('prompt_tokens'))),output=scalar(usage.get('eval_count',usage.get('completion_tokens'))),
                seconds=scalar(completion.get('elapsed_generation_transport_seconds')),
                reported_seconds=scalar(seconds)/1e9 if scalar(seconds) is not None and usage.get('duration_unit')=='nanoseconds' else None))
            if call['kind']=='R2':
                prompt=record.get('request',{}).get('prompt','')
                if 'SOURCE_APPENDIX_POLICY\n' in prompt:
                    policy=decode(prompt.split('SOURCE_APPENDIX_POLICY\n',1)[1].split('\n',1)[0])
                    if policy.get('status')=='NOT_DISPLAYED':omitted+=1
                    elif policy.get('status') in ('DISPLAYED_BOUNDED_MODEL_CARDS','DISPLAYED_ENTIRE_ORIGINAL_APPENDIX'):exposed+=1
                    else:unknown_exposure+=1
                else:unknown_exposure+=1
        elif call['kind']=='INITIALIZER' and record.get('status')=='RESERVED':shared=True
    for label,key in [('provider_input_tokens','input'),('provider_output_tokens','output'),('provider_seconds','seconds'),('provider_reported_duration_seconds','reported_seconds')]:
        values=[r[key] for r in completion_usage if r['kind']!='HISTORICAL_INITIALIZER']
        row[label]=sum(values) if total is not None and len(values)==total and all(x is not None for x in values) else None
        row[label+'_known_subtotal']=sum(x for x in values if x is not None)
        for kind,prefix,charged in [('INITIALIZER','initializer',initial),('R2','R2',r2),('HISTORICAL_INITIALIZER','historical_initializer',init.get('historical_starts',0))]:
            stage_values=[r[key] for r in completion_usage if r['kind']==kind]
            row[prefix+'_'+label]=sum(stage_values) if charged is not None and len(stage_values)==charged and all(x is not None for x in stage_values) else None
            row[prefix+'_'+label+'_known_subtotal']=sum(x for x in stage_values if x is not None)
    row.update(historical_initializer_starts=init.get('historical_starts',0),lineage_total_starts=counts.get('lineage_total_starts',total),lineage_ceiling=spec.get('lineage_ceiling',spec['total_starts']))
    row.update(distinct_assessed_operands=len(focus),distinct_assessed_sets=len(sets),initializer_cards=len(evidence['cards']) if 'cards' in evidence else None,
               R2_full_card_calls=exposed,R2_omitted_card_calls=omitted,R2_unknown_card_calls=unknown_exposure,
               native_required_sets=stops[-1].get('required_distinct_sets') if stops else None,native_supported_sets=stops[-1].get('supported_sets') if stops else None)
    detail=dict(catalog=catalog,metric_status=metric_status,native_stops=stops,shared_failure=shared,
        operands=sorted(focus),operand_scope='Saved assessment operands only; not global search completeness',
        exposure_policy=evidence.get('policy'),metrics_authority='Saved producer observations; no rescoring',
        R2_audit_limits=(audit.get('R2_audit') or {}).get('limits'),report_errors=audit.get('report_errors',[]),result_counts=counts)
    if spec.get('pilot_scope')=='INITIALIZER_ONLY':
        import re
        decision=init.get('P0') or {};refs=[w for r in (decision.get('catalog') or {}).get('source_witness_rows',[]) for w in r['witnesses']]
        known=evidence.get('witnesses',{});handles={known[w]['handle'] for w in refs if w in known}
        detail['initialization']=dict(condition=spec['condition'],options=init.get('options'),choice=decision.get('choice'),reason=decision.get('choice_reason'),uncovered=decision.get('uncovered'),
            catalog_rows=(decision.get('catalog') or {}).get('source_witness_rows'),witness_references=len(refs),distinct_witnesses=len(set(refs)),witness_TYPE_coverage=len(handles),total_TYPEs=subject['atoms'],
            witness_limits='Source identity/existence only, not semantic sufficiency or required owner. No target TYPE is selected by the host.',
            catalog_layer_label_observations=[dict(id=s['id'],name=s.get('name'),technical_label_terms=re.findall(r'controller|repository|mapper|entity|enum|utility|utilities|service',s.get('name','').lower())) for s in catalog],
            layer_observation_limit='Literal label terms only, not a semantic layer-splitting verdict; inspect model responsibilities and member map.',
            correction_used=init.get('correction_used'),correction_stage=init.get('correction_stage'),correction_outcome=init.get('status'),final_explicit_owners=decision.get('owners'),R2='NOT_SCHEDULED')
        row.update(condition=spec['condition'],correction_used=init.get('correction_used'),choice=decision.get('choice'),witness_TYPE_coverage=len(handles),R2_status='NOT_SCHEDULED')
        if spec['condition']=='VA-LEGACY5-JOINT-BASELINE-1':
            provisional=init.get('options') or {};final_k=init.get('chosen_k')
            row.update(provisional_k=len(provisional['catalog']) if 'catalog' in provisional else None,
                K_at_lower_boundary=final_k==spec['k_min'] if final_k is not None else None,K_at_upper_boundary=final_k==spec['k_max'] if final_k is not None else None)
            detail['initialization'].update(provisional=provisional,source_bound_boundary_observations='POST_SEAL_DETACHED_LEDGER',
                selected_omitted_evidence=evidence.get('exposure'),presentation=evidence.get('representation'))
    if spec.get('condition') in ('VA-CATALOG-ANCHOR-1','VA-INIT-ONEWAY-CAPACITY-1','VA-LARGE-STAGED-1','VA-SD-SAVED-PREFIX-REPAIR-1','VA-ROLLER-STAGED-1','VA-ROLLER-BUDGETED-HISTORY-1'):
        accepted=init.get('catalog') or {};candidates=init.get('candidate_maps') or []
        detail['initialization']=dict(condition=spec['condition'],catalog_valid=bool(accepted),derived_k=accepted.get('k'),
            raw_rows=accepted.get('raw_rows'),row_binding=accepted.get('row_binding'),anchor_owners=accepted.get('initialization_anchors'),
            scope='Initialization only; provenance after seal, never R2 locks',correction_used=init.get('correction_used'),
            correction_stage=init.get('correction_stage'),correction_outcome=init.get('status'),
            correction_branch=(init.get('correction') or {}).get('kind'),capacity_proof=(init.get('correction') or {}).get('proof'),
            final_explicit_owners=(init.get('P0') or {}).get('owners') or (candidates[-1]['complete_map']['owners'] if candidates else None),
            native_P0_bound=audit.get('accepted_P0',False),accepted_model_decision=audit.get('accepted_model_decision',False))
        if spec.get('stage_plan'):
            detail['initialization'].update(stage_plan=spec['stage_plan'],accepted_batches=init.get('accepted_batches'),partial_owners=init.get('partial_owners'))
        row.update(condition=spec['condition'],catalog_valid=bool(accepted),derived_k=accepted.get('k'),
            anchor_count=len(accepted.get('initialization_anchors',{})),correction_used=init.get('correction_used'),correction_outcome=init.get('status'))
    if spec.get('P0_origin')=='CPU_STRUCTURAL':
        from va_core_r2.contract import packet
        pack=packet(subject['subject'])
        require(p0 is None or p0==pack['P0'],'EXACT_STRUCTURAL_REPORT_P0')
        row.update(k=spec['fixed_k'],P0_origin='CPU_STRUCTURAL',initializer_status='NOT_SCHEDULED',condition=spec['condition'])
        detail.update(structural_provenance=pack['selection'],source_caveats=pack['source_caveats'],
            safe_subject_local_failure=False)
        # Only a durably closed, verified nonterminal provider outcome is local.
        # Unknown reservations, integrity/runtime errors remain batch-halting.
        arm_audits=list((audit.get('R2_audit') or {}).get('arms',{}).values())
        completions=[]
        for call in calls:
            c=call['record'].get('completion')
            if isinstance(c,str):c=decode(c)
            if call['kind']=='R2' and isinstance(c,dict):completions.append(c)
        local_response=(len(completions)==r2 and bool(completions) and
            all(c.get('status') in ('complete','explicit_refusal','truncated') and c.get('terminal_failure') is False for c in completions) and
            completions[-1].get('status') in ('explicit_refusal','truncated'))
        detail['safe_subject_local_failure']=(not shared and total is not None and local_response and
            len(arm_audits)==1 and arm_audits[0].get('terminal',{}).get('status')=='VERIFIED' and
            arm_audits[0].get('closure',{}).get('confirmed_prefix_available') is True and
            not arm_audits[0].get('closure',{}).get('prefix_errors') and not arm_audits[0].get('projection_issues') and
            observation.get('status')=='PROVIDER_FAILURE' and observation.get('stop')=='INFRASTRUCTURE_FAILURE')
        detail['local_failure_policy']='Only verified received refusal/truncation continues siblings; child/engine statuses remain unchanged, no retry. Unknown/integrity/runtime failures halt.'
    return row,detail

def blank(subject,entry):
    entered=entry.get('entry_started',False)
    return dict(subject=subject['subject'],input_id=subject['run_spec']['input_id'],atoms=subject['atoms'],status='UNKNOWN_AFTER_ENTRY' if entered else 'NOT_STARTED',
        k=None,valid_P0=None,end_status=None,initializer_starts=None if entered else 0,R2_starts=None if entered else 0,total_starts=None if entered else 0,
        known_total_lower_bound=(entry.get('confirmed_counts') or {}).get('known_total_lower_bound',0),failure=entry.get('failure')),dict(catalog=[],native_stops=[],shared_failure=entered)

def human(x):
    if x is None:return 'UNAVAILABLE'
    if type(x) is float:return f'{x:.12g}'
    return str(x).replace('|','\\|').replace('\n',' ')

def export(root,output):
    root=Path(root);output=Path(output);plan=read(root/'BATCH_PLAN.json');state=read(root/'BATCH.json')
    require(state['plan_sha256']==sha(raw(plan)),'EXPORT_PLAN_BINDING')
    files={};rows=[];details={};index=[]
    for subject in plan['subjects']:
        n=subject['subject'];entry=state['subjects'][n];target=root/'_results'/n/'va_result.zip';member=n+'/va_result.zip';error=None
        if target.is_file():
            # Preserve every available child byte, even if its integrity or
            # summary cannot be established. Invalid summary claims stay unknown.
            files[member]=target.read_bytes()
            original=root/n/'initializer/ORIGINAL_RESULT.zip'
            if original.is_file():files[n+'/ARCHIVED_PREFIX.zip']=original.read_bytes()
            try:
                row,detail=child_summary(target,subject)
                if entry.get('result_sha256'):require(row['result_sha256']==entry['result_sha256'],'FINISHED_CHILD_CHANGED')
            except Exception as exc:
                error=type(exc).__name__+': '+str(exc);row,detail=blank(subject,dict(entry,entry_started=True,failure=error))
        else:row,detail=blank(subject,entry)
        row['result_member']=member if target.is_file() else None
        row['model_view']=subject['run_spec']['view']
        infrastructure=root/'_results'/n/'infrastructure.json'
        if infrastructure.exists():
            files[n+'/infrastructure.json']=infrastructure.read_bytes();row['infrastructure_load_requests']=read(infrastructure).get('empty_prompt_load_requests')
        else:row['infrastructure_load_requests']=None
        row['infrastructure_status']='AVAILABLE' if infrastructure.exists() else 'UNAVAILABLE_OR_NOT_STARTED'
        rows.append(row);details[n]=detail
        index.append(dict(subject=n,input_id=subject['run_spec']['input_id'],descriptor_sha256=subject['run_spec']['descriptor_sha256'],study_root=str(root/n),
            entry=entry,result_member=row['result_member'],result_sha256=sha(files[member]) if member in files else None,summary_error=error,summary_status=row['status']))
    known=sum(r.get('known_total_lower_bound') or 0 for r in rows);values=[r['total_starts'] for r in rows]
    total=sum(values) if all(x is not None for x in values) else None
    ceiling=plan['maximum_project_starts']
    require(known<=ceiling and (total is None or total<=ceiling),'BATCH_BUDGET_INTEGRITY')
    text=['# Independent fresh Parser-B subjects: '+plan['task'],'',
        'Batch status: '+state['status']+'. Exact charged starts: '+human(total)+'; confirmed lower bound: '+str(known)+'. Ceiling: '+str(ceiling)+', with no budget transfer.',
        'Metrics below are saved producer observations. Missing values remain unavailable; no evaluator or candidate scan runs during export. Catalog labels describe the initial model decision, not guaranteed endpoint responsibilities.',
        '', '| Subject | k / valid P0 | End | Init / R2 / total starts | Commits / movements | Q initial → final | SM initial → final | ICP initial → final | IFN initial → final | NED initial → final |',
        '|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        cell=[r['subject'],human(r.get('k'))+' / '+human(r.get('valid_P0')),human(r.get('end_status') or r['status']),
            ' / '.join(human(r.get(k)) for k in ('initializer_starts','R2_starts','total_starts')),
            human(r.get('commits'))+' / '+human(r.get('movements'))]
        cell+=[' → '.join(human(r.get(side+'_'+m)) for side in ('initial','final')) for m in ('Q','SM','ICP','IFN','NED')]
        text.append('| '+' | '.join(cell)+' |')
    text+=['','Setup/load counts are separate from project starts. Provider token/time totals and known subtotals are scalar columns in RESULTS.csv. Unknown work does not become zero. An unstarted subject has no model P0. Child archives are unchanged and self-contained.','']
    for r in rows:
        d=details[r['subject']];text+=['## '+r['subject'],'',
            'Status: '+r['status']+'; failure/technical reason: '+human(r.get('failure'))+'. Result: '+human(r.get('result_member'))+'.',
            'Model view: '+r['model_view']+'. Stored full evidence and model-visible evidence are reported separately.',
            'Distinct assessed operands: '+human(r.get('distinct_assessed_operands'))+' / '+str(r['atoms'])+'; distinct sets: '+human(r.get('distinct_assessed_sets'))+'. These are observed operands, not whole-graph search coverage.',
            'Initializer cards: '+human(r.get('initializer_cards'))+'; R2 full-card / omitted-card / unknown exposures: '+' / '.join(human(r.get(k)) for k in ('R2_full_card_calls','R2_omitted_card_calls','R2_unknown_card_calls'))+'. Omitted source remains retained; no retrieval is added.',
            '', '| Service | Model name | Initial members | Endpoint members |','|---|---|---:|---:|']
        for service in d['catalog']:text.append('| '+' | '.join(human(service.get(k)) for k in ('id','name','initial_members','final_members'))+' |')
        if not d['catalog']:text+=['No accepted native model catalog is available.']
        if d.get('initialization',{}).get('R2')=='NOT_SCHEDULED':
            init=d['initialization'];text+=['','Initializer only: no R2 scheduled. Choice: '+human(init['choice'])+'. Reason: '+human(init['reason']),
                'Shared mechanical correction used/outcome: '+human(init['correction_used'])+' / '+human(init['correction_outcome']),
                'Uncovered/cross-cutting concerns: '+human(init['uncovered']),
                'Referenced TYPE coverage: '+str(init['witness_TYPE_coverage'])+'/'+str(init['total_TYPEs'])+'. '+init['witness_limits'],
                'Catalog rows, source references and both proposed options: `INDEX.json.details.'+r['subject']+'.initialization`.']
            for row in init['catalog_rows'] or []:text.append('- '+(human(row['name'])+': ' if 'name' in row else '')+human(row['responsibility'])+'; witnesses '+(', '.join(row['witnesses']) or 'NONE_SUPPLIED'))
            if 'provisional' in init:text.append('Provisional K: '+human(r.get('provisional_k'))+'; final K at lower/upper declared boundary: '+human(r.get('K_at_lower_boundary'))+' / '+human(r.get('K_at_upper_boundary'))+'. Saturation is descriptive, not a target or failure.')
            text+=['Literal layer-label observations: '+human(init['catalog_layer_label_observations'])+'. '+init['layer_observation_limit']]
        elif 'initialization' in d:
            init=d['initialization'];text+=['','Initializer condition: '+init['condition']+'. Catalog valid: '+human(init['catalog_valid'])+
                '; derived k: '+human(init['derived_k'])+'; correction used/outcome: '+human(init['correction_used'])+' / '+human(init['correction_outcome'])+
                '; native P0 bound: '+human(init['native_P0_bound'])+'. Anchors are initialization provenance, not semantic quality or R2 restrictions.',
                'Correction branch: '+human(init.get('correction_branch'))+'. A one-way capacity branch narrows model choices during correction only; it does not certify architectural quality.',
                'Model-selected anchors and full explicit owner map: see INDEX.json details.initialization and the unchanged child STATES.jsonl/CALLS.jsonl.',
                '', '| Derived service | Model anchor | Responsibility |','|---|---|---|']
            for binding,raw_row in zip(init.get('row_binding') or [],init.get('raw_rows') or []):
                text.append('| '+' | '.join(human(x) for x in (binding['service_id'],binding['handle'],raw_row.get('responsibility')))+' |')
        for stop in d['native_stops']:text.append('Native stop: '+human(stop.get('status'))+'; required sets '+human(stop.get('required_distinct_sets'))+', supported '+human(stop.get('supported_sets'))+'; '+human(stop.get('reason'))+'.')
        text.append('')
    if plan.get('external_evaluation'):
        from va.external_eval import table,COLS,LABELS
        panels=['## External source-TYPE evaluation (independent of Q)',''];external_rows=[]
        for subject in plan['subjects']:
            n=subject['subject'];path=root/'_results'/n/'EXTERNAL_EVALUATION.json'
            if path.is_file():
                ledger=read(path);files[n+'/EXTERNAL_EVALUATION.json']=path.read_bytes()
                if ledger.get('source_caveats'):
                    panels += ['Saved P0 source caveats (detached; not model advice):']
                    for caveat in ledger['source_caveats']:
                        panels += ['- '+caveat['observation']+' Contrary evidence: '+caveat['contrary_evidence']+' Endpoint: '+human(caveat.get('endpoint_observation'))]
                    panels += ['Endpoint ownership observation: '+human(ledger.get('source_change_observation'))]
                if ledger.get('signed_deltas'):
                    panels += ['', 'Signed deltas (new P0 minus predesignated archived P0): '+', '.join(label+'='+human(ledger['signed_deltas'][col]['value']) for col,label in zip(COLS,LABELS))+'. No aggregate winner or architectural accuracy claim.']
                    external_rows.append(dict(subject=n,state='Signed delta new minus archived P0',**{label:ledger['signed_deltas'][col]['value'] for col,label in zip(COLS,LABELS)},**{label+'_status':ledger['signed_deltas'][col]['new_status']+'/'+ledger['signed_deltas'][col]['reference_status'] for col,label in zip(COLS,LABELS)}))
                if ledger.get('boundary_observations'):
                    from va.joint_audit import prose
                    panels+=prose(ledger['boundary_observations'])
                if ledger.get('rows'):
                    displayed=([ledger['archived_reference']] if ledger.get('archived_reference') else [])+ledger['rows']
                    panels += [n+(' — detached archived reference / new initializer; exact same evidence, no metric-based selection.' if ledger.get('archived_reference') else ''),table(dict(rows=displayed))]
                    for state_row in displayed:
                        external_rows.append(dict(subject=n,state=state_row['label'],K=state_row.get('K'),evaluation_id=state_row.get('evaluation_id'),
                            condition=state_row.get('binding',{}).get('condition'),coverage=state_row.get('coverage',{}).get('ratio'),
                            R=state_row['metrics']['IFN'].get('support',{}).get('provider_incidence_count'),
                            boundary_pair_count=state_row.get('boundary_support',{}).get('pair_count'),boundary_site_count=state_row.get('boundary_support',{}).get('site_count'),
                            B=state_row['metrics']['Static_ICP'].get('support',{}).get('boundary_weight'),T=state_row['metrics']['Static_ICP'].get('support',{}).get('total_weight'),
                            SM_intra_mean=state_row['metrics']['SM'].get('support',{}).get('intra_mean'),SM_ordered_inter_mean=state_row['metrics']['SM'].get('support',{}).get('ordered_inter_mean'),
                            F=state_row['metrics']['CHM_E'].get('support',{}).get('F'),U=state_row['metrics']['CHM_E'].get('support',{}).get('U'),
                            parent_sha256=state_row.get('binding',{}).get('parent'),
                            **{label:state_row['metrics'][col].get('value') for col,label in zip(COLS,LABELS)},
                            **{label+'_status':state_row['metrics'][col]['status'] for col,label in zip(COLS,LABELS)},
                            **{label+'_reason':state_row['metrics'][col].get('reason_code') for col,label in zip(COLS,LABELS)}))
                        panels.append(state_row['label']+': full TYPE coverage '+human(state_row.get('coverage',{}).get('ratio'))+'; F='+human(state_row['metrics']['CHM_E'].get('support',{}).get('F'))+', U='+human(state_row['metrics']['CHM_E'].get('support',{}).get('U'))+'. Metric-local NA/status/cause retained in EXTERNAL_RESULTS.csv and the evidence ledger.')
                else:panels += [n+': evaluation UNAVAILABLE — '+str(ledger.get('error'))]
            else:panels += [n+': evaluation UNAVAILABLE — no stored evaluation ledger. Run evaluate-saved; no model starts.']
        panels += ['', 'Q remains the internal R2 objective. Historical metrics below retain their original profile. No best checkpoint selection.',
            'Imported historical starts: '+str(plan.get('historical_starts',0))+'; new ceiling '+str(ceiling)+'; lineage ceiling '+str(plan.get('lineage_ceiling',ceiling))+'.',
            'Catalog responsibility coverage remains limited; a valid repair is not semantic certification.', '', '## Original producer observations and progress', '']
        if plan['task'] in ('VA-RESPONSIBILITY-CATALOG-PILOT-1','VA-LEGACY5-JOINT-BASELINE-1'):
            start=text.index('## '+plan['subject_order'][0]) if '## '+plan['subject_order'][0] in text else len(text)
            text=panels+['# Initializer-only pilot accounting','', 'Maximum3 starts per subject /'+str(ceiling)+' total. No R2, Q, candidate scan, metric-based selection or semantic retry. Unknown work remains charged.','',
                '| Subject | K | Sizes | Valid P0 | Correction | Init / R2 starts | Failure |','|---|---|---|---|---|---|---|']+[
                '| '+' | '.join(human(v) for v in (r['subject'],r.get('k'),r.get('initial_sizes'),r.get('valid_P0'),r.get('correction_used'),str(r.get('initializer_starts'))+' / '+str(r.get('R2_starts')),r.get('failure')))+' |' for r in rows]+text[start:]
        else:text=panels+text
        files['EXTERNAL_RESULTS.csv']=csv_write(external_rows)
    text+=['## Cohort retained','', 'Completed, not scheduled: '+', '.join(plan['completed_not_scheduled'])+'.']
    text+=['Deferred, not removed: '+r['subject']+' — '+r['reason']+'.' for r in plan['deferred_not_removed']]
    if plan.get('task')=='VA-B6-STRUCT-CORE-R2-1':
        text=[line.replace('Independent fresh Parser-B subjects','Saved CPU_STRUCTURAL P0s and independent R2 arms').replace('Catalog labels describe the initial model decision, not guaranteed endpoint responsibilities.','Catalog labels are inherited structural IDs, not model-authored responsibilities.').replace('Model name','Inherited structural label').replace('no model P0','no imported P0').replace('No accepted native model catalog','No imported structural catalog') for line in text]
        text=['# CORE5 exact structural P0 versus last confirmed R2 endpoint','', 'Primary: current external SM (higher), Static ICP and IFN (lower); raw support and metric-local missingness retained. Q is separate. No held-out, optimal-K or semantic-success claim. Zero initializer calls; inherited construction is not zero historical work.', 'Inherited work: '+human(plan['inherited_construction']), '']+text
    continuation=read(root/'CONTINUATION.json') if (root/'CONTINUATION.json').is_file() else None
    if continuation:
        text=['# Authenticated continuation (original failure preserved)','',
              'Historical R2 starts/scans: 1/1. New starts: '+str(None if total is None else total-1)+
              '; remaining allowance at activation: JPetStore44, other subjects45 each,224 new /225 cumulative.',
              'Original failed root is read-only. Its complete journal prefix and exact exception remain in child AUDIT disconnected_diagnostics.',
              'Parent result SHA-256: '+continuation['parent_result_sha256'],'']+text
        files['CONTINUATION.json']=raw(continuation)
        for n in ('PARENT_BATCH.json','PARENT_STUDY.json'):
            if (root/n).is_file():files[n]=(root/n).read_bytes()
    files['REPORT.md']=('\n'.join(text)+'\n').encode();files['RESULTS.csv']=csv_write(rows)
    index_record=dict(version='va5-result-v1',plan=plan,state=state,subjects=index,details=details,
        counts=dict(total_starts=total,known_total_lower_bound=known,ceiling=ceiling),durable_root=str(root),archive_member_hashes={n:sha(b) for n,b in files.items()})
    if continuation:
        index_record['counts'].update(historical_R2_starts=1,historical_scans=1,new_starts_after_continuation=None if total is None else total-1,new_starts_ceiling=224)
    if plan.get('historical_starts'):
        index_record['counts'].update(historical_initializer_starts=plan['historical_starts'],lineage_total_starts=None if total is None else plan['historical_starts']+total,lineage_ceiling=plan['lineage_ceiling'])
    files['INDEX.json']=raw(index_record);output.mkdir(parents=True,exist_ok=True)
    name=plan.get('result_name','va5_result.zip');require(name in ('va_core5_r2_result.zip','va5_result.zip','va2_result.zip','va_pf_result.zip','pf_fix_result.zip','va_dt_result.zip','va_sd_result.zip','va_ar_result.zip','va_quality2_result.zip','va_legacy5_result.zip'),'REGISTERED_RESULT_NAME')
    target=output/name;part=output/(name+'.part')
    with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in files.items():z.writestr(n,b)
    with zipfile.ZipFile(part) as z:
        require(len(z.namelist())==len(set(z.namelist())) and z.testzip() is None,'BATCH_ARCHIVE_VALIDATION')
        for n,h in index_record['archive_member_hashes'].items():require(sha(z.read(n))==h,'BATCH_MEMBER_BYTES')
    part.replace(target);result=dict(status=state['status'],study_root=str(root),review=dict(path=str(target),sha256=sha(target.read_bytes())),counts=index_record['counts'])
    print('SAVED RESULT PATH:',target,flush=True);return result
