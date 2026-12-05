"""Read-only cost projection. Unknown dispatch never becomes a zero charge."""

def classification(stage):
    physical=stage.get('physical_starts')
    usage=stage.get('usage') or {}
    completed=bool(stage.get('completion')) or stage.get('response_received') is True or stage.get('usable') is True or stage.get('provider_status') in ('complete','ok') or stage.get('response_status') in ('complete','ok')
    events=bool(stage.get('provider_events'))
    dispatched=(isinstance(physical,int) and not isinstance(physical,bool) and physical>0) or completed or any(usage.get(k) is not None for k in ('prompt_eval_count','eval_count'))
    reserved=stage.get('reserved') is True or stage.get('reservation_status') in ('RESERVED','CHARGED','AMBIGUOUS_CHARGED') or stage.get('status') in ('RESERVED','AMBIGUOUS_CHARGED')
    unissued=stage.get('reservation_status')=='NOT_RESERVED' or (stage.get('native_scope') or {}).get('reserved') is False or stage.get('status') in ('PREFLIGHT_UNISSUED','BLOCKED_UNISSUED')
    if dispatched:return 'DISPATCHED_CONTRADICTORY_UNISSUED' if unissued else 'DISPATCHED'
    if unissued and not reserved and not events:return 'DEFINITELY_UNISSUED'
    return 'POSSIBLY_DISPATCHED'

def numeric(value):return type(value) in (int,float) and value>=0

def project(stages):
    classes=[classification(s) for s in stages];tokens={}
    for field,key in (('input_tokens','prompt_eval_count'),('output_tokens','eval_count')):
        known=0;unknown=0;known_stages=0
        for s,c in zip(stages,classes):
            value=(s.get('usage') or {}).get(key)
            if c=='DEFINITELY_UNISSUED':continue
            if type(value) is int and value>=0:known+=value;known_stages+=1
            else:unknown+=1
        tokens[field]=dict(total=known if unknown==0 else None,known_subtotal=known,unknown_stage_count=unknown,known_usage_stage_count=known_stages)
    timings={}
    for field in ('stage_seconds','host_seconds','provider_seconds','preparation_seconds','scan_seconds','validation_seconds'):
        values=[s.get(field) for s in stages];known=[v for v in values if numeric(v)]
        timings[field]=dict(total=sum(known) if len(known)==len(values) else None,known_subtotal=sum(known),unknown_stage_count=len(values)-len(known))
    return dict(schema='dispatch-aware-usage-projection-v1',stages=len(stages),classification_counts={c:classes.count(c) for c in sorted(set(classes))},
        stage_classifications=classes,tokens=tokens,timings=timings,
        unissued_host_work_seconds=sum(s.get('stage_seconds',s.get('host_seconds',0)) for s,c in zip(stages,classes) if c=='DEFINITELY_UNISSUED' and numeric(s.get('stage_seconds',s.get('host_seconds')))),
        timing_notice='Independent projections of overlapping/nested scopes; do not add fields. Missing fine-grained unissued work remains unknown.')
