"""Detached postseal evaluation and single-run formatting; no endpoint selection."""
from pathlib import Path
import json, hashlib, zipfile, csv, io
from global_k54.common import read,exact,save,digest,now,require

def usage(out):
    out=Path(out);base=out/'baselines/current_monolith';rows=[]
    for p in sorted(base.glob('**/RESPONSE.json')):
        r=read(p);response=r['response'];request=read(p.with_name('REQUEST.json'));intent=read(p.with_name('INTENT.json'));cap=read(p.with_name('CAPACITY.json'))
        rows.append(dict(stage='Maker_K' if p.parent.name=='K' else 'Maker_concern',path=str(p),input_tokens=response.get('prompt_eval_count'),
          output_tokens=response.get('eval_count'),cached_input_tokens=response.get('prompt_eval_cached_count',0),model_wall_seconds=r['wall_seconds'],
          context_input_tokens=cap['input_tokens'],options=request.get('options'),started_UTC=intent['started_UTC'],ended_UTC=r['completed_UTC']))
    calls=out/'optimizer/MODEL_CALLS.jsonl'
    if calls.exists():
        for r in map(json.loads,calls.read_text().splitlines()):
            u=r.get('usage') or {}
            rows.append(dict(stage='Optimizer',logical_id=r['logical_id'],input_tokens=u.get('prompt_eval_count'),output_tokens=u.get('eval_count'),
              cached_input_tokens=u.get('prompt_eval_cached_count',0),model_wall_seconds=r['model_wall_seconds'],context_input_tokens=r['capacity']['input_tokens'],
              options=r['options'],started_UTC=r['started_UTC'],ended_UTC=r['ended_UTC'],returned=r['returned']))
    stages={}
    for stage in ('Maker_concern','Maker_K','Optimizer'):
        selected=[r for r in rows if r['stage']==stage]
        stages[stage]=dict(calls=len(selected),input_tokens=sum(r['input_tokens'] or 0 for r in selected),output_tokens=sum(r['output_tokens'] or 0 for r in selected),
          cached_input_tokens_included_in_input=sum(r['cached_input_tokens'] or 0 for r in selected),model_wall_seconds=sum(r['model_wall_seconds'] for r in selected),
          peak_context_input_tokens=max((r['context_input_tokens'] for r in selected),default=None))
    model=read(out/'baselines/MODEL_IDENTITY.json')
    return dict(stages=stages,calls=rows,total_scientific_calls=len(rows),Maker_model_identity=model,
      optimizer_provider=read(out/'optimizer/PROVIDER_IDENTITY.json'),
      provider_lifecycles=dict(Maker=1,Optimizer=1,sequential=True,provider_sharing=False,empty_setup_load_requests=2,warmup_generations=0),
      stage_commands={k:read(out/n) for k,n in [('parser','PREPARE_COMMAND.json'),('Maker','MAKER_COMMAND.json')]},
      timing_note='Model time is nested in stage wall time; phases are not additive; exclusive active/wait time unmeasured',monetary_cost=None,compute_units=None)

def report_fixed(out,auth,binding,result,seal):
    out=Path(out);report=out/'report';report.mkdir()
    require(seal['endpoint'] is not None,'SEALED_ENDPOINT_REQUIRED')
    baseline=auth['b'];h=auth['h'];endpoint=seal['endpoint'];owners={r['entity_id']:r['service_id'] for r in endpoint['state']['assignments']}
    require(set(owners)==set(baseline['type_order']),'ENDPOINT_TYPE_COVERAGE')
    services=h['configuration']['service_ids'];final=[services.index(owners[t]) for t in baseline['type_order']]
    from global_k54.official import measure
    exact(report/'OFFICIAL_INTENT.json',dict(started_UTC=now(),baseline_seal_sha256=digest(auth['seal']),endpoint_seal_sha256=digest(seal),selection_dependency=False))
    initial=measure(auth['f'],baseline['canonical_assignment']);last=measure(auth['f'],final)
    delta={k:dict(absolute=last[k]-initial[k],relative_percent=None if initial[k]==0 else (last[k]-initial[k])/initial[k]*100) for k in ('SM','Static_ICP','IFN','NED_5_20','NED_R')}
    from fractions import Fraction
    native=result['arms'][0];q0=Fraction(binding['initial_Q']);q1=Fraction(endpoint['Q']['exact'])
    data=dict(status='COMPLETE',mode='FRESH_RAW_COMPOSITE',subject=auth['d']['subject_id'],source_binding=auth['d']['scientific_binding'],
      N=baseline['N'],K=baseline['chosen_K'],occupied_K=baseline['occupied_K'],candidate_row_capacity=binding['candidate_rows'],
      descriptor_sha256=hashlib.sha256(auth['descriptor'].read_bytes()).hexdigest(),
      baseline_seal=auth['seal'],endpoint_seal=seal,baseline_ownership=h['assignment'],endpoint_ownership=endpoint['state']['assignments'],
      type_order=baseline['type_order'],service_ids=services,initial_official=initial,endpoint_official=last,signed_endpoint_minus_baseline=delta,
      Q=dict(initial=dict(exact=str(q0),decimal=float(q0)),endpoint=dict(exact=str(q1),decimal=float(q1)),delta=dict(exact=str(q1-q0),decimal=float(q1-q0))),
      native=native,initial_binding=binding,source_fallback_v2='OFF',experimental_repair='OFF',historical_endpoint_replacement=False,
      evaluation=dict(evaluator='global_k54.official.measure',evaluated_UTC=now(),baseline_and_endpoint_sealed_before_evaluation=True,legacy_observations='UNAVAILABLE_NOT_REQUESTED; no pre-optimizer official evaluation'))
    # Retain corrected large-field reader for compact native trajectory only.
    with zipfile.ZipFile(result['review']['path']) as z:
        audit=json.loads(z.read('AUDIT.json'));data['native_phase_clocks']=audit['timings'];data['postclosure_reporting']=audit['postclosure_reporting']
        csv.field_size_limit(128*1024*1024)
        keep={'round','status','terminal_reason','retained_state_id','Q','confirmed_round','cumulative_movements','commit_reference','selected_stage_origin','timing'}
        data['native_trajectory']=[{k:v for k,v in r.items() if k in keep} for r in csv.DictReader(io.StringIO(z.read('TRAJECTORY.csv').decode()))]
    exact(report/'RUN_RESULTS.json',data);cost=usage(out);exact(report/'USAGE.json',cost)
    rows='\n'.join(f"| {k} | {initial[k]:.12g} | {last[k]:.12g} | {v['absolute']:+.12g} | {v['relative_percent'] if v['relative_percent'] is not None else 'undefined'} |" for k,v in delta.items())
    # Current-run labels are distinct from release-level saved-fixture qualification.
    run_plan=read(out/'RUN_PLAN.json')
    repository_label=json.dumps(run_plan.get('repository_key','UNKNOWN'),ensure_ascii=True)
    subject_label=json.dumps(auth['d']['subject_id'],ensure_ascii=True)
    commit_label=json.dumps(auth['d']['scientific_binding'].get('commit','UNKNOWN'),ensure_ascii=True)
    text=f'''**COMPLETE — one fresh supported raw-checkout → Baseline Maker → native LLM optimizer invocation.**

The new single-input authority adapter preserves the frozen Maker and native optimizer, including K/constructor, graph/Q, focus/search/acceptance, exclusions/history, model settings and stopping. P5 B/C remain retained; P5 A, source fallback V2 and experimental repair remain OFF. No historical membership or model response supplied a fresh stage.

The admitted checkout for repository {repository_label}, subject {subject_label}, commit {commit_label} produced N={baseline['N']}, K={baseline['chosen_K']} and candidate-row capacity {binding['candidate_rows']} from the actual sealed output. The optimizer ended with {native['status']}: {native['starts']} starts, {native['scan_entries']} scans, {native['rounds']} rounds, {native['commits']} commits and {native['movements']} movements. A normal abstention/scope limit is an execution outcome, not a requirement for a quality gain or global convergence.

| Metric | Baseline | Endpoint | Signed change | Relative % |
|---|---:|---:|---:|---:|
{rows}

Native Q changed from {q0} ({float(q0):.12g}) to {q1} ({float(q1):.12g}); exact change {q1-q0}. Both official rows were evaluated only after both outputs were sealed and never entered selection. All raw operands, exact labelled ownership and endpoint identities are in RUN_RESULTS.json. Historical cohort rows remain unchanged.

Scientific calls: {cost['total_scientific_calls']}; stage token counts, context peaks, actual options/model identities and timings are in USAGE.json. Maker and optimizer used their original separate sequential provider lifecycles in one L4; setup loads are separate from scientific generations. Model time is nested in arm time; exclusive active/wait time and billing were not measured. No total-time speedup is claimed.

Current-run source and ownership bindings are recorded in RUN_RESULTS.json. Saved-fixture binding checks are separate release-qualification evidence; this command does not rerun those checks. Any supplied CHECKS.json must be read in its declared scope. The current K and ownership come from this invocation's sealed Maker output. The frozen ten-subject campaign and the closed DayTrader comparison adapter were not invoked or modified.

This report describes the current admitted Maven/Parser-B invocation. Supported input limits and release-level qualification are documented separately in the run guide and release manifest. This run alone does not establish arbitrary Java support, unseen generalization, repeatability or architectural superiority. The original source/build admission limits remain. Raw records and the executed notebook are persisted separately; see REPRODUCE.md and the detached laptop delivery receipt.
'''
    (report/'REPORT.md').write_text(text,encoding='utf-8')

def package(compact,target):
    compact,target=Path(compact),Path(target)
    def identity(p):
        b=p.read_bytes();return dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
    manifest={p.relative_to(compact).as_posix():identity(p) for p in sorted(compact.rglob('*')) if p.is_file() and p.name!='MANIFEST.json'}
    save(compact/'MANIFEST.json',dict(schema='compact-payload-sha256-v1',files=manifest))
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(compact.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(compact).as_posix())
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None,'ZIP_CRC')
        for n,i in manifest.items():require(len(z.read(n))==i['bytes'] and hashlib.sha256(z.read(n)).hexdigest()==i['sha256'],'PAYLOAD:'+n)
    return identity(target)
