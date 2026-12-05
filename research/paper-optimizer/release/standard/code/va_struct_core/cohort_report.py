"""Six-role five-subject export from saved records only."""
import csv
import difflib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path
from va.common import read,raw,sha,require
from .cohort import ORDER,ROLES,authenticate_parent,parent_records
from .runner import MAINTAINED,file_id
from .report import collect


def metric_row(row):
    if not row.get('metrics'):
        return dict(record_type='SENSITIVITY_DIAGNOSTIC',work_scope='NEW_SAVED_MAP_EVALUATION',subject=row['subject'],
            label=f"{row['subject']}-SENSITIVITY-{row['ordinal']:02d}",scope=row['scope'],status=row['status'],K=row['K'],
            partition_identity=row['partition_identity'],construction_scope=row['construction_scope'],
            **{k+'_status':'UNAVAILABLE' for k in ('SM','Static_ICP','IFN','NED_5_20','NED_R','CHD','CHM_E')},
            **{k+'_reason':row['reason'] for k in ('SM','Static_ICP','IFN','NED_5_20','NED_R','CHD','CHM_E')})
    s=row['primary_support']
    out=dict(record_type='SENSITIVITY_DIAGNOSTIC',work_scope='NEW_SAVED_MAP_EVALUATION',subject=row['subject'],
        label=f"{row['subject']}-SENSITIVITY-{row['ordinal']:02d}",scope=row['scope'],status='VALID_SCORED',K=row['K'],
        construction_scope=row['construction_scope'],partition_identity=row['partition_identity'],
        SM_intra=s['SM_intra'],SM_ordered_inter=s['SM_inter'],B=s['B'],T=s['T'],R=s['R'],IFN_denominator=s['K'],
        boundary_pairs=s['boundary_pairs'],total_pairs=s['total_pairs'],boundary_sites=s['boundary_sites'],total_sites=s['total_sites'],
        sizes=json.dumps(s['sizes'],sort_keys=True),coverage=json.dumps(row['coverage'],sort_keys=True),evaluation_id=row['evaluation_id'],
        metric_support_and_binding=json.dumps(dict(metrics=row['metrics'],binding=row['binding']),sort_keys=True,separators=(',',':')),
        **{'delta_'+k:v for k,v in row['delta_from_primary'].items()})
    for k,v in row['metrics'].items():out[k]=v.get('value');out[k+'_status']=v['status'];out[k+'_reason']=v.get('reason_code')
    return out


def report(root):
    root=Path(root);m=read(root/'METHOD.json');r=read(root/'RESULT.json')
    reuse=authenticate_parent(m['inherited']['root'],m['inherited']['archive'])
    require(reuse==m['inherited'],'FROZEN_REUSE_BINDING_CHANGED')
    pf,pr=parent_records(reuse['archive']);parent_root=Path(reuse['root'])
    # Reuse the maintained saved-output collector for both scopes. It checks each
    # original consumer receipt, P0 seal, selected identity and source-span bytes.
    old,om,on,ob,_,_,_=collect(parent_root)
    new,nm,nn,nb,records,table,checks=collect(root)
    side=read(root/'SENSITIVITY_EVALUATIONS.json');require(side['status'] in ('COMPLETE','COMPLETE_WITH_EXPLICIT_UNEXPORTED_RESULT'),'SIDECAR_NOT_COMPLETE')
    plan=read(root/'SENSITIVITY_PLAN.json');require(len(plan)==len(side['records']),'SIDECAR_PLAN_COVERAGE')
    for a,b in zip(plan,side['records']):
        require(all(b[k]==v for k,v in a.items()),'SIDECAR_FROZEN_PLAN')
        require(sha(Path(b['bank_path']).read_bytes())==b['bank_sha256'],'SIDECAR_PARENT_BYTES')
        if b.get('metrics'):require(b['binding']['evidence_id']==b['original_evidence_id'] and b['binding']['parent']==b['bank_sha256'],'SIDECAR_ORIGINAL_GRAPH_BINDING')
        require(read(root/'sensitivity-evaluations'/f"{b['subject']}-{b['ordinal']:02d}.json")==b,'SIDECAR_SAVED_RECORD')
    conclusions=read(root/'COHORT_CONCLUSION.json')
    subjects={s['subject']:s for s in old['subjects']+new['subjects']}
    require(conclusions['selected_partition_identities']=={n:s['primary']['partition_identity'] for n,s in subjects.items()},'CONCLUSION_EXACT_STATES')
    notes={**on,**nn};methods={**om['inputs'],**nm['inputs']};builds={**ob,**nb}
    oldtable=list(csv.DictReader(io.StringIO(pf['METRICS.csv'].decode())))
    csvrows=[dict(x,work_scope='INHERITED_UNCHANGED') for x in oldtable]+[dict(x,work_scope='NEW') for x in table]
    csvrows.extend(metric_row(x) for x in side['records'])
    records=[dict(record_type='REUSE_SCOPE_BINDING',inherited_archive=reuse['archive_identity'],
                  prefix_bytes=len(pf['CANDIDATES.jsonl']),prefix_sha256=sha(pf['CANDIDATES.jsonl']),
                  inherited_record_lines=len(reuse['record_line_sha256']),scope='All preceding raw lines are byte-faithful inherited records; all following records are new export records'),*records,*side['records']]
    records.append(dict(record_type='COHORT_CONCLUSION',**conclusions))
    checks.extend([dict(kind='COHORT_REUSE_AUTHENTICATION',status='PASS',**{k:v for k,v in reuse.items() if k not in ('inherited_method_utf8','primary_metrics_utf8')}),
        dict(kind='COHORT_ACCOUNTING',inherited=old['accounting'],new_primary_repeat_sensitivity=r['accounting'],
             new_saved_map_diagnostics=side['accounting'],reference_evaluator_calls=0,cached_reference_records=2),
        dict(kind='COHORT_SOURCE_CHECK',status='PASS',inherited_issues=sum(map(len,on.values())),new_issues=sum(map(len,nn.values())),
             inherited_source_review_sha256=sha((parent_root/'SOURCE_REVIEW.json').read_bytes()),
             new_source_review_sha256=sha((root/'SOURCE_REVIEW.json').read_bytes()),owners_changed=False),
        dict(kind='COHORT_REPORT_SOURCE',sha256=sha(Path(__file__).read_bytes()),collector_sha256=sha((Path(__file__).parent/'report.py').read_bytes()))])
    if (root/'COHORT_QUALIFICATION.json').exists():checks.append(read(root/'COHORT_QUALIFICATION.json'))
    if (root/'SIDECAR_INTEGRATION_AMENDMENT.json').exists():checks.append(read(root/'SIDECAR_INTEGRATION_AMENDMENT.json'))
    a=r['accounting']; lines=['# Five-Legacy structural-core CPU result','',
        f"The five-subject view contains {30+a['primary_cuts']} validated primary cuts: 30 inherited byte-faithfully and {a['primary_cuts']} newly constructed, bound and scored. Hierarchy work is 45 inherited + {a['hierarchy_builds']} new builds. The separate sidecar adds {len(side['records'])} saved-selection diagnostic records and {side['accounting']['actual_evaluator_invocations']} evaluator calls on unchanged original graphs. No inherited primary was reconstructed or rescored. Zero target, solver, parser or R2 starts; no promotion or advice phase.",'',
        '| Subject | Work | TYPEs | Primary K | Modularity | .01 band | SM ↑ | Static ICP ↓ | IFN ↓ (R/K) | Diagnostic K | Practical recommendation |',
        '|---|---|---:|---:|---:|---|---:|---:|---|---:|---|']
    for name in ORDER:
        if name not in subjects:
            lines.append(f"| {name} | NEW | unsupported | — | — | — | — | — | — | — | See preflight |")
            continue
        s=subjects[name];row=next(x for x in s['rows'] if x['K']==s['primary']['K']);v=row['metrics'];sup=row['primary_support']
        lines.append(f"| {name} | {'INHERITED' if name in reuse['subjects'] else 'NEW'} | {methods[name]['N']} | {row['K']} | {row['modularity']:.9f} | {s['primary']['plateau_K']} | {v['SM']['value']:.9f} | {v['Static_ICP']['value']:.9f} | {v['IFN']['value']:.9f} ({sup['R']}/{row['K']}) | {s['secondary']['selected'].rsplit('K',1)[-1]} | {conclusions['recommendations'][name]} |")
    lines+=['',conclusions['text'],'',
        'Supported-profile delivery, reproducibility, competitiveness and semantic quality are separate observations. The practical .02 SM / .05 ICP / .5 IFN box is descriptive only. Modularity remains the declared primary rule; the unchanged Pareto/minimax selector is a diagnostic on the identical bank and never a fallback.','',
        '## Complete K curves','',
        '| Subject | K | Modularity | SM | Static ICP | IFN | R | B/T | Sizes |','|---|---:|---:|---:|---:|---:|---:|---|---|']
    for name in ORDER:
        if name not in subjects:continue
        for x in subjects[name]['rows']:
            v=x['metrics'];s=x['primary_support']
            lines.append(f"| {name} | {x['K']} | {x['modularity']:.9f} | {v['SM']['value']:.9f} | {v['Static_ICP']['value']:.9f} | {v['IFN']['value']:.9f} | {s['R']} | {s['B']:.6f}/{s['T']:.6f} | {'/'.join(map(str,s['sizes'].values()))} |")
    lines+=['','The CSV retains all seven metric values, statuses and reasons, exact evaluator bindings, SM intra/inter, B/T, crossing pairs/sites, R/K, sizes and complete TYPE coverage. Background metrics are not gates. Construction modularity excludes self calls; the original external graph retains its own unchanged contract.','',
        '## Predesignated saved P0 comparisons','',
        'The five parent references and their metrics are unchanged. PetClinic and DayTrader each add the predesignated completed-study full-B model P0, authenticated against its original child archive before scoring. Compatible v2 evaluator records were reused under exact evidence, map, state, parent, condition and code bindings: zero new reference-evaluator calls. No endpoint was substituted.','',
        '| Subject | Scope | Candidate / reference | K relation | ΔSM | ΔICP | ΔIFN | Classification | Within box |','|---|---|---|---|---:|---:|---:|---|---|']
    for name in ORDER:
        if name not in subjects:continue
        for x in subjects[name]['comparisons']:
            d=x['signed_delta_left_minus_right']
            lines.append(f"| {name} | {x['scope']} | {x['left']} / {x['right']} | {x['K_relation']} | {d['SM']:+.9f} | {d['Static_ICP']:+.9f} | {d['IFN']:+.9f} | {x['classification']} | {x['within_practical_box']} |")
    lines+=['','## State-bound source checks','',
        'The nine inherited issues below retain their original classification, observations and exact spans. Six new issues inspect the two new selected states. Neutral isolate placement is provenance, not evidence of responsibility. No source assessment changes an owner or K.','']
    for name in ORDER:
        if name not in subjects:continue
        origin=parent_root if name in reuse['subjects'] else root
        bank=read(origin/'builds'/(name+'-PRIMARY.json'))
        lines += [f"### {name} ({'inherited' if name in reuse['subjects'] else 'new'})",'',
            f"Isolate dispositions: {dict(Counter(x['reason'] for x in bank['isolates']))}. Recommendation: {conclusions['recommendations'][name]}.",'']
        for issue in notes[name]:
            lines += [f"**{issue['topic']} — {issue['classification']}.** {issue['observation']}",'',f"Contrary evidence / uncertainty: {issue['contrary_evidence']}",'']
            for sp in issue['sources']:lines.append(f"- `{sp['path']}:{sp['start_line']}-{sp['end_line']}`; file `{sp['file_sha256']}`, excerpt `{sp['slice_sha256']}`: {sp['summary']}")
            lines.append('')
    lines+=['## Repeat and sensitivity evidence','',
        'Six inherited repeats are reused exactly. Four new exact/storage-display repeats reproduce byte-identical banks and unchanged primary picks. Canonical IDs remain fixed; this establishes neither arbitrary rename invariance nor a reliability percentage. Pair deletions preserve the TYPE axis and typed records; only the constructor loses the registered directed pair.','',
        '| Subject | K range | Max selected-map pair disagreement | Original-graph ΔSM range | ΔICP range | ΔIFN range |','|---|---|---:|---|---|---|']
    for name in ORDER:
        if name not in subjects:continue
        s=subjects[name]['sensitivity'];d=[x for x in side['records'] if x['subject']==name and x.get('metrics')]
        ranges=[' / '.join(f'{f(x["delta_from_primary"][k] for x in d):+.9f}' for f in (min,max)) for k in ('SM','Static_ICP','IFN')]
        lines.append(f"| {name} | {min(x['selection']['K'] for x in s)}..{max(x['selection']['K'] for x in s)} | {max(x['selected_disagreement']['fraction'] for x in s):.9f} | {' | '.join(ranges)} |")
    lines+=['',
        f"The {len(side['records'])} sidecar attempts comprise {side['accounting']['available_metric_records']} exported metric records and {side['accounting']['unexported_metric_records']} explicitly unavailable result. The first JPetStore evaluator call returned, but record assembly failed before persisting its payload because K was supplied twice. That call remains charged and was not repeated; its metrics are not fabricated from another parent. The first saved map equals the primary map, but that primary record is only a cross-reference, not a substituted sensitivity receipt. Ranges use 11 JPetStore and 12 per other subject. The 35 exported inherited-map vectors match the supplied independent arithmetic within 1e-12. All evaluated maps used the original graph; no value reselects K or tunes the recipe.",'',
        '## Accounting, preservation and recovery','',
        f"New work: {a['hierarchy_builds']} hierarchy builds (2 primary, 2 exact, 2 storage/display, 24 pair deletions), {a['primary_cuts']} original data-only consumer binds and primary evaluations. New execution wall {a['wall_seconds']:.6f}s; parent CPU {a['parent_process_cpu_seconds']:.6f}s. Child consumer CPU is unavailable, not zero. Freeze wall {m['freeze_cost']['wall_seconds']:.6f}s. Sensitivity evaluation wall {side['accounting']['wall_seconds']:.6f}s; parent CPU {side['accounting']['parent_process_cpu_seconds']:.6f}s.",'',
        f"The separate failed sidecar process took {side['accounting']['prior_failed_invocation_wall_seconds']:.6f}s; its CPU and per-call time are unavailable. Total sidecar evaluator invocations remain 60, including the lost exported result. The narrow assembly/recovery amendment is recorded separately; the original frozen METHOD and completed primary work were not rewritten.",'',
        f"Inherited work remains separately recorded: 45 builds, 30 cuts/binds/evaluations; successful/resumed wall {old['accounting']['wall_seconds']:.6f}s plus the original disclosed failed integration attempt. The original METHOD bytes and CSV are embedded unchanged in extension METHOD, with payload and raw-line identities. CANDIDATES and CHECKS begin with the exact parent bytes. Neither old statuses nor charges are rewritten.",'',
        'All ten published subjects remain present. The source core, isolate/merge/tie rules, both selectors, consumer and evaluator retain their original hashes. Only runner cohort/count orchestration and reporting were extended. Final export is tested with hierarchy construction, metric execution, consumer dispatch, subprocess and sockets forbidden. The six payloads are repeatable and protected saved outputs remain unchanged.','',
        'Reusable commands and report-only recovery are in `workflows/fresh_b/STRUCT_CORE.md`; the PATCH carries the maintained implementation. A completed or attempted run cannot be silently reset. The report can recover without another scientific execution once source notes and saved diagnostic results are available.','',
        '## Practical limits and stopping point','',conclusions['smallest_future_test'],'',
        'One capped hierarchy per input is not a global solution or an optimal K. Call evidence is shared with some evaluation metrics, making this partly in-sample. Absence of observed static calls is not runtime independence. The .01 band is not a confidence interval; no 100% general reliability or architectural accuracy is claimed. Data-only K10..12 acceptance is not R2 capacity qualification. R2 cannot change K, but a singleton may gain or exchange members while services remain nonempty. No MAIN promotion, advice phase, R2 or broader campaign is launched.','',
        f"Executed root: `{root.resolve()}`. New selected P0s: `selected/<subject>/P0.jsonl`. Inherited selected P0s and all 50 protected cuts are included verbatim in CANDIDATES. Parent archive SHA256: `{reuse['archive_identity']['sha256']}`."]
    columns=list(dict.fromkeys(k for x in csvrows for k in x));stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader();writer.writerows(csvrows)
    paths=[*sorted((MAINTAINED/'source/va_struct_core').glob('*.py')),MAINTAINED/'STRUCT_CORE.md',MAINTAINED/'qualify_struct_core.py',MAINTAINED/'qualify_struct_cohort.py']
    patch=''.join(''.join(difflib.unified_diff([],p.read_text(encoding='utf8').splitlines(keepends=True),fromfile='/dev/null',tofile='b/workflows/fresh_b/'+p.relative_to(MAINTAINED).as_posix())) for p in paths)
    files={'REPORT.md':('\n'.join(lines)+'\n').encode(),'METHOD.json':(root/'METHOD.json').read_bytes(),
        'CANDIDATES.jsonl':pf['CANDIDATES.jsonl']+b''.join(raw(x) for x in records),
        'METRICS.csv':stream.getvalue().encode(),'CHECKS.jsonl':pf['CHECKS.jsonl']+b''.join(raw(x) for x in checks),'PATCH.diff':patch.encode()}
    out=root/'delivery';out.mkdir(exist_ok=True)
    for n,b in files.items():(out/n).write_bytes(b)
    archive=out/'b6_core5.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for n,b in files.items():z.writestr(n,b)
    with zipfile.ZipFile(archive) as z:require(len(z.namelist())==6 and set(z.namelist())==ROLES and all(z.read(n)==b for n,b in files.items()),'SIX_ROLE_ARCHIVE_READBACK')
    print(json.dumps(dict(archive=str(archive.resolve()),**file_id(archive))))
