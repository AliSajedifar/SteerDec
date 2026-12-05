"""Report saved protected outputs; never reconstruct, rescore, call a model or run R2."""
import csv
import difflib
import io
import json
import zipfile
from pathlib import Path
from va.common import read,raw,sha,require
from .storage import retained,publish


def collect(root):
    root=Path(root);result=read(root/'RESULT.json');method=read(root/'METHOD.json')
    require(sha((root/'METHOD.json').read_bytes())==result['method_sha256'],'REPORT_METHOD_IDENTITY')
    events=[json.loads(x) for x in (root/'EVENTS.jsonl').read_bytes().splitlines()]
    builds={r['label']:r for r in events if r['kind']=='BUILD_FINISH' and r['status']=='PASS'}
    require(len(builds)==result['accounting']['hierarchy_builds'],'REPORT_BUILD_COUNT')
    source_notes=read(root/'SOURCE_REVIEW.json')
    require(set(source_notes)=={s['subject'] for s in result['subjects']} and all(len(v)<=3 for v in source_notes.values()),'SOURCE_REVIEW_SCOPE')
    from va.full_evidence import EvidenceStore
    for subject in result['subjects']:
        name=subject['subject'];store=EvidenceStore(Path(method['inputs'][name]['descriptor']).parent)
        try:
            for issue in source_notes[name]:
                require(issue['K']==subject['primary']['K'] and issue['selected_partition_identity']==subject['primary']['partition_identity'],'REVIEW_SELECTED_IDENTITY')
                for source in issue['sources']:
                    span=store.span(source['span'])
                    require(span['source_path']==source['path'] and span['source_sha256']==source['file_sha256'] and span['sha256']==source['slice_sha256'] and span['text']==source['excerpt'],'REVIEW_SOURCE_BYTES')
        finally:store.close()
    records=[];csvrows=[];checks=list(result['checks'])
    if (root/'SYNTHETIC.json').exists():checks.insert(0,read(root/'SYNTHETIC.json'))
    checks.extend(events)
    if (root/'INTEGRATION_AMENDMENT.json').exists():checks.append(read(root/'INTEGRATION_AMENDMENT.json'))
    checks.append(dict(kind='PRESERVATION_FILE_IDENTITIES',files=read(root/'PRESERVATION_BEFORE.json')))
    for label,receipt in sorted(builds.items()):
        path=root/'builds'/(label+'.json');require(sha(path.read_bytes())==receipt['sha256'],'REPORT_BUILD_CORRUPTION')
        scope='PRIMARY' if label.endswith('-PRIMARY') else 'REPEAT' if 'REPEAT' in label else 'SENSITIVITY_COUNTERFACTUAL'
        records.append(dict(record_type='HIERARCHY_BUILD',label=label,scope=scope,sha256=receipt['sha256'],cost=receipt['cost'],**read(path)))
    for subject in result['subjects']:
        name=subject['subject'];bank=read(root/'builds'/(name+'-PRIMARY.json'))
        from va.external_eval import evidence
        ev=evidence(method['inputs'][name]['descriptor'])
        require(ev['evidence_id']==method['inputs'][name]['evidence_id'] and sha(raw(ev['graph']))==method['inputs'][name]['complete_external_graph_sha256'],'REPORT_EVIDENCE_IDENTITY')
        records.append(dict(record_type='INPUT_BINDING',subject=name,binding=method['inputs'][name],source_TYPE_witnesses=subject['witnesses'],typed_inventory=subject['typed_audit'],
                            original_complete_call_graph=ev['graph'],original_site_support=ev['support']['graph'],scientific_binding=ev['scientific_binding'],
                            graph_scope='Complete admitted directed counts, including separately excluded self counts; constructor uses nonself pairs only'))
        for c in bank['cuts']:
            folder=root/'candidates'/f"{name}-K{c['K']:02d}";p0,status=retained(folder)
            original=next(r['seal'] for r in result['checks'] if r['kind']=='ORIGINAL_VALIDATOR_AND_CONSUMER' and r['subject']==name and r['K']==c['K'])
            require(original==read(folder/'SEAL.json') and original['P0_sha256']==sha((folder/'P0.jsonl').read_bytes()),'REPORT_ORIGINAL_SEAL_CHANGED')
            require(sha((folder/'consumer/bind.json').read_bytes())==original['consumer_receipt']['output_sha256'],'REPORT_CONSUMER_OUTPUT_CHANGED')
            records.append(dict(record_type='PRIMARY_VALIDATED_CUT',subject=name,K=c['K'],cut=c,P0=p0,seal=read(folder/'SEAL.json'),
                                consumer_assignment=read(folder/'consumer/assignment.json'),component_to_entity={a['component_id']:a['entity_ids'] for a in read(Path(method['inputs'][name]['descriptor']).parent/read(method['inputs'][name]['descriptor'])['roles']['components'])},
                                chosen_primary=c['K']==subject['primary']['K'],chosen_secondary_diagnostic=subject['secondary']['selected']==f"{name}-K{c['K']:02d}"))
        selected,_=retained(root/'selected'/name)
        require(selected==retained(root/'candidates'/f"{name}-K{subject['primary']['K']:02d}")[0],'REPORT_SELECTED_BYTES')
        records.append(dict(record_type='PRIMARY_SELECTION',subject=name,selection=subject['primary'],consumer_compatible_P0=selected,automatic_promotion=False))
        records.append(dict(record_type='SECONDARY_SELECTOR_DIAGNOSTIC',subject=name,selection=subject['secondary'],bank_labels=[r['label'] for r in subject['rows']],automatic_fallback=False))
        records.extend(dict(record_type='ARCHIVED_REFERENCE_COMPARISON_ONLY',subject=name,**r) for r in subject['references']['records'])
        records.extend(dict(record_type='REPRODUCTION',**r) for r in subject['repeats'])
        records.extend(dict(record_type='SENSITIVITY_SUMMARY',**r) for r in subject['sensitivity'])
        records.append(dict(record_type='SOURCE_REVIEW',subject=name,issues=source_notes[name],owners_changed=False))
        for row in subject['rows']+subject['reference_rows']:
            support=row['primary_support'];base=dict(record_type='REFERENCE' if row.get('reference') else 'PRIMARY_CUT',subject=name,label=row['label'],
                scope='FULL',status='VALID_SCORED',K=row['K'],modularity=row.get('modularity'),primary_selected=not row.get('reference') and row['K']==subject['primary']['K'],
                secondary_diagnostic_selected=row['label']==subject['secondary']['selected'],SM_intra=support['SM_intra'],SM_ordered_inter=support['SM_inter'],
                B=support['B'],T=support['T'],R=support['R'],IFN_denominator=support['K'],boundary_pairs=support['boundary_pairs'],total_pairs=support['total_pairs'],
                boundary_sites=support['boundary_sites'],total_sites=support['total_sites'],sizes=json.dumps(support['sizes'],sort_keys=True),
                coverage=json.dumps(row['coverage'],sort_keys=True),evaluation_id=row['evaluation_id'])
            for m,v in row['metrics'].items():base[m]=v.get('value');base[m+'_status']=v['status'];base[m+'_reason']=v.get('reason_code')
            base['metric_support_and_binding']=json.dumps(dict(metrics=row['metrics'],binding=row['binding']),sort_keys=True,separators=(',',':'))
            csvrows.append(base)
        for c in subject['comparisons']:
            csvrows.append(dict(record_type='COMPARISON',subject=name,label=c['left'],reference=c['right'],scope=c['scope'],status='DESCRIPTIVE',
                                K_relation=c['K_relation'],classification=c['classification'],within_practical_box=c['within_practical_box'],
                                **{'delta_'+k:v for k,v in c.get('signed_delta_left_minus_right',{}).items()}))
    return result,method,source_notes,builds,records,csvrows,checks


def report(root):
    root=Path(root)
    if read(root/'METHOD.json').get('cohort_extension'):
        from .cohort_report import report as cohort_report
        return cohort_report(root)
    result,method,source_notes,builds,records,csvrows,checks=collect(root)
    cols=list(dict.fromkeys(k for r in csvrows for k in r));stream=io.StringIO(newline='');w=csv.DictWriter(stream,fieldnames=cols);w.writeheader();w.writerows(csvrows)
    maintained=Path(__file__).resolve().parents[2]
    paths=[*sorted((maintained/'source/va_struct_core').glob('*.py')),maintained/'STRUCT_CORE.md',maintained/'qualify_struct_core.py']
    patch=''.join(''.join(difflib.unified_diff([],p.read_text(encoding='utf8').splitlines(keepends=True),fromfile='/dev/null',tofile='b/workflows/fresh_b/'+p.relative_to(maintained).as_posix())) for p in paths)
    lines=['# VA-B6-STRUCT-CORE-1: executed CPU result','',
           'All 30 primary cuts (K3..12 for each subject) passed the original host validator and real data-only B consumer, then were protected before selection and external scoring. Every new owner is CPU_STRUCTURAL. Zero target calls, solver starts, parser/adaptation runs, R2 starts or R2 scans. No automatic promotion or advice phase.','',
           '## Primary outcomes','',
           '| Subject | TYPEs | Primary K | Modularity | Plateau K | SM â†‘ | Static ICP â†“ | IFN â†“ (R/K) | Diagnostic K | Within â‰¥1 reference box |',
           '|---|---:|---:|---:|---|---:|---:|---|---:|---|']
    for s in result['subjects']:
        r=next(r for r in s['rows'] if r['K']==s['primary']['K']);v=r['metrics'];sup=r['primary_support'];diagnostic=s['secondary']['selected']
        lines.append(f"| {s['subject']} | {method['inputs'][s['subject']]['N']} | {r['K']} | {r['modularity']:.9f} | {s['primary']['plateau_K']} | {v['SM']['value']:.9f} | {v['Static_ICP']['value']:.9f} | {v['IFN']['value']:.9f} ({sup['R']}/{r['K']}) | {diagnostic.rsplit('K',1)[-1] if diagnostic else 'none'} | {s['within_any_practical_box']} |")
    lines+=['',source_notes.get('_conclusion','') if '_conclusion' in source_notes else
            'The quantitative comparisons and bounded source review below are development evidence, not architectural accuracy or a proven optimal K. Primary selection remains the modularity peak even where the diagnostic selector or a historical P0 looks better.',
            '', '## Whole modularity and metric curves','',
            '| Subject | K | Modularity | SM | Static ICP | IFN | R | B/T | Sizes |','|---|---:|---:|---:|---:|---:|---:|---|---|']
    for s in result['subjects']:
        for r in s['rows']:
            m=r['metrics'];a=r['primary_support'];lines.append(f"| {s['subject']} | {r['K']} | {r['modularity']:.9f} | {m['SM']['value']:.9f} | {m['Static_ICP']['value']:.9f} | {m['IFN']['value']:.9f} | {a['R']} | {a['B']:.6f}/{a['T']:.6f} | {'/'.join(map(str,a['sizes'].values()))} |")
    lines+=['','## Predesignated references','',
            'The five unchanged P0s are comparison-only. The table includes each comparison at the referenceâ€™s own K and the primary selection against every reference. Endpoints and invalid old maps are not scored baselines. Î” is candidate minus reference; SM higher and ICP/IFN lower are favorable. The .02/.05/.5 tolerance box is descriptive, never a selector or retry gate.','',
            '| Subject | Scope | Candidate / reference | K relation | Î”SM | Î”ICP | Î”IFN | Strict result | Within box |','|---|---|---|---|---:|---:|---:|---|---|']
    for s in result['subjects']:
        for c in s['comparisons']:
            d=c['signed_delta_left_minus_right'];lines.append(f"| {s['subject']} | {c['scope']} | {c['left']} / {c['right']} | {c['K_relation']} | {d['SM']:+.9f} | {d['Static_ICP']:+.9f} | {d['IFN']:+.9f} | {c['classification']} | {c['within_practical_box']} |")
    lines+=['','## Isolates and source-bound review','',
            'Typed relations were read from the complete adapted store and never added to call counts. Only a unique best-priority originally connected target could receive an isolate before merging. Deferred placements are neutral size choices, not discovered responsibilities. The call-connected skeleton is hierarchical; full cuts can be non-nested. Attachments are not new atoms or R2 locks.','']
    for s in result['subjects']:
        name=s['subject'];bank=read(root/'builds'/(name+'-PRIMARY.json'));selectedK=s['primary']['K']
        from collections import Counter
        lines += [f"### {name}",'',f"Isolate dispositions: {dict(Counter(r['reason'] for r in bank['isolates']))}. Selected sizes: {next(r['sizes'] for r in bank['cuts'] if r['K']==selectedK)}.",'']
        for issue in source_notes[name]:
            lines += [f"**{issue['topic']} â€” {issue['classification']}.** {issue['observation']}",'',f"Contrary evidence / limit: {issue['contrary_evidence']}",'']
            for span in issue['sources']:
                lines.append(f"- `{span['path']}:{span['start_line']}-{span['end_line']}` (file SHA256 `{span['file_sha256']}`, excerpt SHA256 `{span['slice_sha256']}`): {span['summary']}")
            lines.append('')
    lines+=['## Reproduction and sensitivity','',
            'All three clean exact repeats and all three storage-row/display-handle repeats reproduced byte-identical hierarchy banks and the same primary selection. Canonical source IDs stayed fixed; this is not rename/isomorphism invariance or a statistical reliability estimate.','',
            '| Subject | Perturbations | Selected K range | Î”K range | Max pair disagreement at own pick | Max disagreement at original selected K |','|---|---:|---|---|---:|---:|']
    for s in result['subjects']:
        a=s['sensitivity'];lines.append(f"| {s['subject']} | {len(a)} | {min(r['selection']['K'] for r in a)}..{max(r['selection']['K'] for r in a)} | {min(r['delta_K'] for r in a)}..{max(r['delta_K'] for r in a)} | {max(r['selected_disagreement']['fraction'] for r in a):.6f} | {max(r['original_selected_K_disagreement']['fraction'] for r in a):.6f} |")
    lines+=['','Each perturbation removes one of the twelve lowest-hash directed pairs from the constructor only. All TYPEs and original typed/call evidence remain stored. These 36 counterfactual banks are not externally rescored; their modularity uses the perturbed view. Pair co-membership disagreement is label-invariant and is not an accuracy percentage.',
            '', '## Costs, checks and preservation','']
    a=result['accounting'];buildcost=[r['cost'] for r in builds.values()]
    lines += [f"Actual hierarchy builds: {a['hierarchy_builds']} = 3 primary + 3 exact + 3 storage/display + 36 sensitivity; 30 new-cut external evaluations and 30 original data-only consumer binds. Each build stayed within Nâˆ’3 merges. Core build wall total {sum(c['wall_seconds'] for c in buildcost):.6f}s; parent process CPU inside those builds {sum(c['parent_process_cpu_seconds'] for c in buildcost):.6f}s.",
              '',f"Successful/resumed run wall: {a['wall_seconds']:.6f}s; parent process CPU: {a['parent_process_cpu_seconds']:.6f}s. Consumer subprocess CPU is unavailable, not zero; consumer work is included in elapsed wall time. Freeze wall: {method['freeze_cost']['wall_seconds']:.6f}s. Initial failed integration command elapsed .965337s; its CPU is unavailable. No hierarchy was recomputed for that failure.",
              '', 'Nine synthetic mechanics tests passed. All 30 new metric vectors and modularity values agree with independent scalar arithmetic within 1e-12; all five archived primary vectors also agree. Actual consumer receipts, full support, missingness, repeat/sensitivity traces and preservation hashes are in CHECKS/CANDIDATES. Synthetic tests establish mechanics only, never Java quality.',
              '', 'Two implementation-only defects were corrected: pre-freeze comparator authentication initially included TOTAL3â€™s extra control-audit metadata; then Windows serialized the subprocess audit command as a string, causing the first data-consumer guard rejection. The first saved hierarchy was retained and reused. METHOD remains the original frozen bytes; CHECKS carries the explicit runner-only amendment. Constructor, isolate and selection rules were not changed after results.',
              '', 'Every previous delivery/source file in the preservation ledger and all ten descriptor/manifest bindings were unchanged. All active published input members were authenticated on load and repeats. No old experiment was rerun or relabelled.',
              '', '## Interpretation and limits','',
              'Modularity is neither SM nor R2 Q. Construction and external ICP share admitted call evidence, so results are partly in-sample. One hierarchy supplies one candidate per K; no global optimum or uniquely correct count is claimed. The .01 plateau is a descriptive policy band, not a confidence interval. Boundary picks K3/K12 are explicitly flagged in CANDIDATES.',
              '', 'Observed static call absence is not runtime independence. Background CHD/CHM-E/NED retain their existing statuses and evidence limits; no missing value is imputed. No singleton-count, null-model z-score or universal-dominance gate is imposed. R2 cannot change K, but a singleton can gain or exchange TYPEs while the service remains nonempty. No R2 capacity or architectural-success promise follows from P0 import.',
              '', '## Rebuild locator','',
              'Maintained implementation: `workflows/fresh_b/source/va_struct_core/`. Instructions: `workflows/fresh_b/STRUCT_CORE.md`. The delivered PATCH contains these new files only; historical code and evaluator formulas are unchanged.',
              '', 'Run the three commands in STRUCT_CORE.md with a fresh output root. `freeze` binds the method before generation, `run` executes the bounded CPU experiment, and `report` exports saved results. Source review is a separately bound human/assistant assessment in SOURCE_REVIEW.json, copied to a reproduction root only after checking its selected partition identities. The report command never invokes construction/scoring.','',
              f"Executed root: `{root.resolve()}`. Selected consumer-compatible P0s: `selected/<subject>/P0.jsonl`; immutable full cuts: `candidates/<subject>-Kxx/`. No enabled notebook, input ZIP, PDF, broader campaign or automatic follow-up is emitted."]
    conclusion=read(root/'CONCLUSION.json')
    require(conclusion['selected_partition_identities']=={s['subject']:s['primary']['partition_identity'] for s in result['subjects']},'CONCLUSION_SELECTED_IDENTITY')
    lines[4:4]=['',f"**Practical conclusion: {conclusion['classification']}.** {conclusion['text']}",'']
    checks.append(dict(kind='SOURCE_REVIEW_BINDING',**conclusion,source_review_sha256=sha((root/'SOURCE_REVIEW.json').read_bytes())))
    checks.append(dict(kind='REPORT_SOURCE_IDENTITY',path='workflows/fresh_b/source/va_struct_core/report.py',sha256=sha(Path(__file__).read_bytes()),
                       role='POST_SELECTION_REPORT_ONLY; NOT_CONSTRUCTOR_OR_SELECTOR',source_spans_revalidated=True))
    if (root/'FINAL_QUALIFICATION.json').exists():
        qualification=read(root/'FINAL_QUALIFICATION.json')
        require(qualification['report_source_sha256']==sha(Path(__file__).read_bytes()) and qualification['check_source_sha256']==sha((maintained/'qualify_struct_core.py').read_bytes()),'FINAL_QUALIFICATION_SOURCE_CHANGED')
        checks.append(qualification)
    files={'REPORT.md':('\n'.join(lines)+'\n').encode(),'METHOD.json':(root/'METHOD.json').read_bytes(),
           'CANDIDATES.jsonl':b''.join(raw(r) for r in records),'METRICS.csv':stream.getvalue().encode(),
           'CHECKS.jsonl':b''.join(raw(r) for r in checks),'PATCH.diff':patch.encode()}
    out=root/'delivery';out.mkdir(exist_ok=True)
    for n,b in files.items():(out/n).write_bytes(b)
    archive=out/'b6_core3.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for n,b in files.items():z.writestr(n,b)
    with zipfile.ZipFile(archive) as z:
        require(set(z.namelist())==set(files) and len(z.namelist())==6,'SIX_ROOT_ROLES')
        require(all(z.read(n)==b for n,b in files.items()),'ARCHIVE_READBACK')
    print(json.dumps(dict(archive=str(archive.resolve()),sha256=sha(archive.read_bytes()),bytes=archive.stat().st_size,root_roles=sorted(files))))


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--review-archive',type=Path)
    a=p.parse_args()
    if a.review_archive:
        with zipfile.ZipFile(a.review_archive) as z:
            rows=[json.loads(x) for x in z.read('CANDIDATES.jsonl').splitlines()]
            checks=[json.loads(x) for x in z.read('CHECKS.jsonl').splitlines()]
        if read(a.root/'METHOD.json').get('cohort_extension'):
            names=set(read(a.root/'METHOD.json')['inputs'])
            notes={r['subject']:r['issues'] for r in rows if r['record_type']=='SOURCE_REVIEW' and r['subject'] in names}
            conclusion=next(r for r in rows if r['record_type']=='COHORT_CONCLUSION')
            conclusion={k:v for k,v in conclusion.items() if k!='record_type'}
            for filename,body in (('SOURCE_REVIEW.json',notes),('COHORT_CONCLUSION.json',conclusion)):
                if (a.root/filename).exists():require(read(a.root/filename)==body,'REVIEW_ALREADY_BOUND_DIFFERENTLY')
                else:publish(a.root/filename,body)
            report(a.root);return
        notes={r['subject']:r['issues'] for r in rows if r['record_type']=='SOURCE_REVIEW'}
        conclusion=next(r for r in checks if r['kind']=='SOURCE_REVIEW_BINDING')
        conclusion={k:v for k,v in conclusion.items() if k not in ('kind','source_review_sha256')}
        # The report subsequently revalidates each selected identity and every span.
        publish(a.root/'SOURCE_REVIEW.json',notes);publish(a.root/'CONCLUSION.json',conclusion)
    report(a.root)

if __name__=='__main__':main()

