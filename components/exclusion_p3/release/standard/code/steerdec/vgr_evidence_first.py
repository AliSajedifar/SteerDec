"""Native-sized evidence-first requests, separate from historical suffix rendering."""
from copy import deepcopy
from dataclasses import dataclass
import json
from time import perf_counter
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import require
from .weighted_episode_public import SYSTEM, envelope
from .medium_capacity import CapacityError, MediumPayload, POLICY, input_budget
from .negative_focus import apply_format, require_native, CapabilityError
from .context_negative_memory import combined_references
from .vgr_assessment import available, STAGES
from .vgr_coverage import latest_increment
from .vgr_observation import span
from .vgr_feedback import effects
from .vgr_evidence_view import project
from .vgr_evidence_policy import PROFILE, BUGFIX_PROFILE
from .vgr_exploration_aids import build as build_aids
from .focus_output_contract import OUTPUT, REVISION

PROFILES=('mandatory_plus_entire_source_appendix','mandatory_without_source_appendix')


@dataclass(frozen=True)
class Request:
    base: object
    payload_json: str
    accounting: object
    sizing: dict
    selection: dict | None
    projection_audit: dict
    memory_audit: object = None
    history_audit: object = None

    @property
    def payload(self): return json.loads(self.payload_json)
    @property
    def identity(self): return self.accounting.identity
    def reconcile(self, provider): return MediumPayload.reconcile(self,provider)

    def verify(self, model):
        result=self.base.verify(model)
        require(fingerprint(self.payload)==self.projection_audit['request_sha256'],'evidence_request_binding')
        require(all(self.payload[k]==v for k,v in self.base.payload.items() if k not in ('system','prompt','format')),
                'evidence_unchanged_provider_options')
        facts,_=self.accounting.measure(self.payload);input_budget(facts['input_tokens'])
        result.update(payload_sha256=fingerprint(self.payload),input_interface=self.sizing['policy'],matched_token_accounting=facts,
            input_envelope=envelope(self.payload,POLICY),feedback_profile=self.sizing,
            selection_time_no_repeat_mask_enabled=bool(self.selection and self.selection['audit']['certificates']))
        if self.selection:
            require_native(self.selection['native'],self.payload['format'])
            from va.request_contract import verify_selection
            verify_selection(self.selection,self.projection_audit)
            result['selection_format']=self.selection
        return result


def profile_payload(base, view, cards, index, selection=None):
    from va.request_preparation import ACTIVE,payload as prepared_payload
    if ACTIVE.get() is not None: return prepared_payload(base,view,cards,index,selection)
    from va.channel import present,card_text
    view,cards=present(view,cards)
    disclosure=(dict(status='DISPLAYED_ENTIRE_ORIGINAL_APPENDIX',card_count=len(cards)) if index==0 else
        dict(status='NOT_DISPLAYED',reason='Entire source appendix omitted after the full profile failed capacity; unchanged cards remain in bound audit. No retrieval tool is available.'))
    if 'model_channel' in view:
        disclosure=(dict(status='DISPLAYED_BOUNDED_MODEL_CARDS',card_count=len(cards)) if index==0 else
            dict(status='NOT_DISPLAYED',reason='Bounded cards omitted after capacity check; retained in audit, no retrieval.'))
    mandatory={k:v for k,v in view.items() if k!='optional_structural_exploration_aids'}
    decision=canonical_json(mandatory)
    if 'optional_structural_exploration_aids' in view:
        # Append after incumbent and existing evidence even though canonical_json sorts keys.
        decision=decision[:-1]+',\"optional_structural_exploration_aids\":'+canonical_json(view['optional_structural_exploration_aids'])+'}'
    from va.channel import decision_text
    decision=decision_text(view,decision)
    from va.channel import focus_language,focus_system
    text=focus_language().OUTPUT+'\nEVIDENCE_FIRST_DECISION\n'+decision+'\nSOURCE_APPENDIX_POLICY\n'+canonical_json(disclosure)
    if index==0: text+=('\nBOUNDED_MODEL_CARDS\n' if 'model_channel' in view else '\nSOURCE_CARD_APPENDIX (canonical_ids index, unchanged excerpt or null)\n')+card_text(cards,canonical_json(cards))
    return {**base.payload,'system':focus_system(SYSTEM),'prompt':text,'format':selection['format'] if selection else base.payload['format']}


def fit_view(base, accounting, view, cards, audit, *, combined=(), historical=(), universe=(), native=None, aids=None):
    from va.channel import CURRENT
    from va.request_contract import PACKED_REVISION
    ctx=CURRENT.get()
    if ctx is not None and ctx.get('request_contract')==PACKED_REVISION:
        from .refinement_exclusion import scope
        with scope(view,[c.record for c in combined]) as binding:
            request=_fit_view(base,accounting,view,cards,audit,combined=combined,historical=historical,universe=universe,native=native,aids=aids)
            request.selection['admission_context']=deepcopy(binding)
            return request
    return _fit_view(base,accounting,view,cards,audit,combined=combined,historical=historical,universe=universe,native=native,aids=aids)


def _fit_view(base, accounting, view, cards, audit, *, combined=(), historical=(), universe=(), native=None, aids=None):
    from va import budgeted_history
    if budgeted_history.enabled():
        return budgeted_history.fit(base,accounting,view,cards,audit,combined=combined,historical=historical,universe=universe,native=native,aids=aids)
    require(accounting.verified,'VGR_native_accounting_required')
    from va.channel import projection_audit,focus_language
    projection=projection_audit(view,cards)
    if projection is not None:audit={**audit,'staged_readable_projection':projection}
    selection=None;start=perf_counter()
    # Both output modes are qualified even when no sets are excluded.
    applied,mask_audit=apply_format(base.payload,universe,combined)
    if native is None: raise CapabilityError('VGR_native_gate_required')
    try:
        if historical: native.qualify_memory()
        receipt=native.check(applied['format'],list(universe),[u.record['focus'] for u in combined])
    except CapabilityError: raise
    except Exception as exc: raise CapabilityError('VGR_native_unavailable:'+str(exc)) from exc
    selection=dict(format=applied['format'],audit=mask_audit,native=receipt,output_contract_revision=focus_language().REVISION)
    if historical:selection['memory_capability_identity']=fingerprint(native.qualify_memory())
    grammar_seconds=perf_counter()-start
    measurements=[]
    for index,profile in enumerate(PROFILES):
        p=profile_payload(base,view,cards,index,selection);current=deepcopy(audit)
        current.update(request_sha256=fingerprint(p),base_request_sha256=fingerprint(base.payload),
            original_public_sha256=fingerprint(json.loads(base.base.public_json)),source_profile=profile,
            omitted_source_appendix=index==1,omission_reason=None if index==0 else deepcopy(measurements[0]['reason_codes']))
        size=len((p['system']+p['prompt']).encode('utf-8'))
        m=dict(profile=profile,utf8_bytes=size,input_tokens=None,native_count_status='UNAVAILABLE',native_count_error=None,
            byte_fit=size<=131072,token_fit=None,wire_schema_bytes=len(canonical_json(p['format']).encode()),reason_codes=[])
        try:
            facts,_=accounting.measure(p,enforce_envelope=False);count=facts['input_tokens']
            require(type(count) is int and count>0,'VGR_missing_native_count')
            m.update(input_tokens=count,native_count_status='MEASURED',token_fit=count<=30720)
        except Exception as exc:
            m.update(native_count_error=type(exc).__name__+': '+str(exc),reason_codes=['NATIVE_COUNT_UNAVAILABLE'])
            if not m['byte_fit']:m['reason_codes'].append('BYTE_CAPACITY_EXCEEDED')
            measurements.append(m)
            raise CapacityError('NATIVE_COUNT_UNAVAILABLE',measurements=measurements,projection_audit=current) from exc
        if not m['byte_fit']:m['reason_codes'].append('BYTE_CAPACITY_EXCEEDED')
        if not m['token_fit']:m['reason_codes'].append('TOKEN_CAPACITY_EXCEEDED')
        m['fits']=m['byte_fit'] and m['token_fit'];measurements.append(m)
        if m['fits']:
            # Select full source/no source using mandatory corrected evidence FIRST.
            # The optional block gets one attempt with this already selected source profile.
            if aids is not None:
                p,current=fit_aids(base,accounting,view,cards,index,selection,p,current,aids)
            return Request(base,canonical_json(p),accounting,dict(policy=view['profile'],selected_profile=index,profile=profile,
                omitted=[] if index==0 else ['entire_source_card_appendix'],measurements=measurements,grammar_seconds=grammar_seconds),selection,current)
    raise CapacityError('CAPACITY_SKIPPED',measurements=measurements,projection_audit=current,
                        reason='Mandatory evidence does not fit; no scientific input or failure examples are dropped.')


def _fit(base, accounting, project_state, round_record, tables, info, limits, *, uses=(), historical=(), universe=(), native=None, aid_profile=True):
    timings={}
    with span(timings, 'coverage_view_construction', nested_in='preparation_seconds'):
        public=json.loads(base.base.public_json);r=round_record
        # Use the same validity and operation-coverage boundary as cache/reuse.
        current_stage=r['stages'][-1]['name']
        round_prefix=r['id'].rsplit(':',1)[0]+':'
        for assessment in project_state['assessments']:
            origin=assessment.get('source_round')
            if origin==r['id']:
                require(assessment.get('source_stage') in STAGES and
                        STAGES.index(assessment['source_stage'])<STAGES.index(current_stage), 'coverage_future_assessment')
            elif isinstance(origin,str) and origin.startswith(round_prefix) and origin[len(round_prefix):].isdigit():
                require(int(origin[len(round_prefix):])<r['number'], 'coverage_future_round_assessment')
        eligible=[a if a.get('table_hash') in tables else {**a,'table_hash':None} for a in project_state['assessments']]
        known=available(dict(assessments=eligible),tables,info,r['context'])
        valid={t['candidate_table_hash']:t for _,t in known}
        combined,attribution=combined_references(historical,uses)
        h=r.get('incumbent_table');incumbent=(tables[h],tables[h]['selected']) if h else None
        adverse=effects(info['contract'],info['state'],incumbent[1]) if incumbent else None
        if adverse:adverse={k:v for k,v in adverse.items() if k not in ('affected_service_terms','services_with_lower_CF')}
        active=dict(limits=limits,round=r['number'],stage=r['stages'][-1]['name'],
            inherited_lineage_starts=project_state['inherited_attempts'],inherited_movements=project_state['inherited_movements'],
            new_starts_reserved=project_state['new_starts'],scan_entries=project_state['fresh_scans'],new_commits=project_state['commits'],
            used_movements=project_state['edits'],remaining_movements=15-project_state['edits'],
            focus_components=6,scan_limit=public['limits']['scan_limit'])
        commits=[dict(source=a['reservation']['slot'],operation=a['endpoint']['verification']['operation'],
            gain=str(a['endpoint']['verification']['gain_Q_w']),status='CONFIRMED_OWN_PATH_HISTORY; not a current candidate')
            for a in info['attempts'] if a.get('outcome')=='committed' and a.get('endpoint')]
        facts=latest_increment(project_state,r,tables,info)
        # A repeated cached use has its complete provenance in the R certificate, while
        # the original assessment stays in the single memory only once.
        view,cards,audit=project(public,project_state['assessments'],list(valid.values()),r['context_id'],r['id'],
            incumbent,json.loads(base.reference_json),active,attribution,coverage_facts=facts,incumbent_adverse=adverse,commits=commits,current_table_hashes=[s['assessment']['table_hash'] for s in r['stages'] if s.get('assessment')])
        from va import budgeted_history
        if budgeted_history.enabled():budgeted_history.annotate(view,project_state['assessments'],tables,audit,r)
        if not aid_profile:
            view['profile']=BUGFIX_PROFILE;audit['profile']=BUGFIX_PROFILE
        audit['view_sha256']=fingerprint(view)
        aids=build_aids(public,view['working_memory']['known_coverage_now']) if aid_profile else None
        if aid_profile:
            audit['feedback_observation']['exploration_aids']=dict(status='NOT_ATTEMPTED_UNTIL_MANDATORY_FITS',efficacy='UNMEASURED')
        audit.update(project_assessments_sha256=fingerprint(project_state['assessments']),
            valid_table_hashes=sorted(valid),current_round_uses_sha256=fingerprint([u.record for u in uses]),
            historical_certificates_sha256=fingerprint([h.record for h in historical]))
    audit.update(timings)
    return fit_view(base,accounting,view,cards,audit,combined=combined,historical=historical,universe=universe,native=native,aids=aids)


def fit_aids(base, accounting, view, cards, index, selection, mandatory, audit, aids):
    """One optional measurement; never reselect source or remove mandatory facts."""
    brief, provenance = aids
    decorated = deepcopy(view)
    decorated['optional_structural_exploration_aids'] = brief
    candidate = profile_payload(base,decorated,cards,index,selection)
    size = len((candidate['system']+candidate['prompt']).encode('utf-8'))
    measurement = dict(utf8_bytes=size,input_tokens=None,byte_fit=size<=131072,token_fit=None,
                       scope='complete request with selected source profile and entire optional aid block')
    try:
        facts,_ = accounting.measure(candidate,enforce_envelope=False)
        count = facts['input_tokens']
        require(type(count) is int and count>0, 'VGR_missing_native_count')
        measurement.update(input_tokens=count,token_fit=count<=30720)
    except Exception as exc:
        measurement['count_error']=type(exc).__name__+': '+str(exc)
    fits = measurement['byte_fit'] and measurement['token_fit'] is True
    observation = dict(status='DISPLAYED' if fits else 'EXPLORATION_AIDS_NOT_DISPLAYED_CAPACITY',
                       source_profile_preserved=PROFILES[index],measurement=measurement,
                       brief=deepcopy(brief),provenance=provenance,efficacy='UNMEASURED')
    audit['feedback_observation']['exploration_aids']=observation
    if fits:
        from va.channel import projection_audit,focus_language
        projection=projection_audit(decorated,cards)
        if projection is not None:audit['staged_readable_projection']=projection
        audit.update(request_sha256=fingerprint(candidate),view_sha256=fingerprint(decorated))
        return candidate,audit
    return mandatory,audit


def fit(base, accounting, project_state, round_record, tables, info, limits, **options):
    """Default successor observation profile; optional aids never restrict choices."""
    return _fit(base,accounting,project_state,round_record,tables,info,limits,**options)


def fit_bugfix(base, accounting, project_state, round_record, tables, info, limits, **options):
    """Offline bugfix-only reference, not project-dependent online routing."""
    return _fit(base,accounting,project_state,round_record,tables,info,limits,aid_profile=False,**options)


def fit_support_contrast(base, accounting, project_state, round_record, tables, info, limits, **options):
    """Explicit experimental entrypoint; no coordinator or policy enables it.

    Finish the original R2 request (source selection and aids included) first.
    RESCUE returns that exact object. Scientific conflicts are never capacity
    fallbacks. Only the optional substitution gets a single extra measurement.
    """
    original = fit(base,accounting,project_state,round_record,tables,info,limits,**options)
    if not round_record.get('incumbent_table'):
        return original
    from .vgr_support_contrast import collect, reduce
    incumbent,current,history,cutoff = collect(project_state,round_record,tables,info)
    contrast = reduce(json.loads(base.base.public_json),incumbent,current,history,
                      context_id=round_record['context_id'],cutoff=cutoff)
    return fit_contrast_once(original,contrast)


def fit_contrast_once(original, contrast):
    """Fit a pure projection into an already valid full R2 Request, once."""
    from dataclasses import replace
    if contrast is None: return original
    require(isinstance(original,Request) and original.accounting.verified and
            fingerprint(original.payload) == original.projection_audit['request_sha256'] and
            original.sizing['measurements'][-1]['fits'] is True, 'contrast_valid_base_required')
    p = original.payload
    prefix,rest = p['prompt'].split('EVIDENCE_FIRST_DECISION\n',1)
    decision,suffix = rest.split('\nSOURCE_APPENDIX_POLICY\n',1)
    view = json.loads(decision)
    require(view['incumbent'] is not None, 'contrast_incumbent_required')
    from .vgr_support_contrast import PROFILE as CONTRAST_PROFILE
    require(contrast['profile'] == CONTRAST_PROFILE and contrast['binding'] == dict(
        evaluation_context_id=view['working_memory']['evaluation_context_id'],parent_state_id=view['parent']['parent_state_id'],
        incumbent_operation_id=view['incumbent']['operation_id'],incumbent_Q=view['incumbent']['Q']), 'contrast_request_binding')
    require(len(contrast['examples'])<=4 and
            sum(e['label']=='OBSERVED_POSITIVE_ALTERNATIVE' for e in contrast['examples'])<=3 and
            sum(e['label']=='BEST_OBSERVED_LEGAL_NONPOSITIVE' for e in contrast['examples'])<=1, 'contrast_slot_limit')
    view['working_memory'].pop('nonpositive_examples')
    view['working_memory']['support_contrast'] = deepcopy(contrast)
    # Preserve every other field and the exact already-selected source suffix.
    candidate = {**p,'prompt':prefix+'EVIDENCE_FIRST_DECISION\n'+canonical_json(view)+'\nSOURCE_APPENDIX_POLICY\n'+suffix}
    measurement = dict(utf8_bytes=len((candidate['system']+candidate['prompt']).encode()),
                       input_tokens=None, count_status='UNAVAILABLE', attempts=1)
    try:
        facts,_ = original.accounting.measure(candidate,enforce_envelope=False)
        count = facts['input_tokens']
        require(type(count) is int and count > 0, 'contrast_missing_native_count')
        measurement.update(input_tokens=count,count_status='MEASURED')
    except Exception as exc:
        measurement['error'] = type(exc).__name__+': '+str(exc)
        status = 'SUPPORT_CONTRAST_ACCOUNTING_UNAVAILABLE'
    else:
        status = ('DISPLAYED' if measurement['utf8_bytes'] <= 131072 and count <= 30720 else
                  'SUPPORT_CONTRAST_CAPACITY_NONFIT')
    audit = deepcopy(original.projection_audit)
    audit['support_contrast'] = dict(profile=contrast['profile'],status=status,measurement=measurement,
        base_request_sha256=fingerprint(p), source_and_aids_preserved=True, efficacy='UNMEASURED')
    if status != 'DISPLAYED':
        return replace(original,projection_audit=audit)
    audit.update(request_sha256=fingerprint(candidate),view_sha256=fingerprint(view))
    sizing = {**deepcopy(original.sizing),'optional_profile':contrast['profile']}
    return replace(original,payload_json=canonical_json(candidate),projection_audit=audit,sizing=sizing)
