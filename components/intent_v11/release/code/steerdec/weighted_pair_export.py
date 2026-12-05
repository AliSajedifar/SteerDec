"""Small AI review projection from a closed authoritative report; full audit separate."""
import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import zipfile

from .v3_turbomq import canonical_json
from .weighted_representation import require
from .weighted_pair_report import tables


def sha(raw):return hashlib.sha256(raw).hexdigest()
def raw_json(value):return (canonical_json(value)+'\n').encode()


def archive_files(payload, target, schema):
    target=Path(target);require(not target.exists(),'archive_must_be_new')
    manifest={'schema':schema,'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in payload.items()}}
    require('MANIFEST.json' not in payload,'manifest_is_generated')
    target.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for n,b in sorted(payload.items()):
            require(not Path(n).is_absolute() and '..' not in Path(n).parts,'unsafe_archive_member')
            z.writestr(n,b)
        z.writestr('MANIFEST.json',raw_json(manifest))
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None,'archive_CRC')
        for n,entry in manifest['files'].items():require(sha(z.read(n))==entry['sha256'],'archive_readback_hash')
    return {'filename':target.name,'path':str(target),'sha256':sha(target.read_bytes()),'bytes':target.stat().st_size,'members':manifest['files']}


def archive_audit(root, target):
    root=Path(root)
    # The caller supplies an evidence-only tree, not a checkout or runtime/model directory.
    payload={}
    for p in sorted(root.rglob('*')):
        if not p.is_file():continue
        rel=p.relative_to(root)
        require(not any(x in ('.git','runtime-workspace','models','credentials') for x in rel.parts),'audit_root_contains_runtime_or_credentials')
        if p.name.endswith('.lock'):continue
        payload[rel.as_posix()]=p.read_bytes()
    return archive_files(payload,target,'weighted-paired-full-audit-v1')


def provider_projection(state):
    files={}
    if state is None:return files
    for a in state['attempts']:
        slot=a['reservation']['slot'];prefix='provider/slot-'+str(slot)
        files[prefix+'/request.json']=raw_json(a['reservation']['payload'])
        receipts=[]
        for event in a['provider_events']:
            row=deepcopy(event)
            if row['kind']=='transport_start':
                row['data'].pop('payload',None);row['data']['request_member']=prefix+'/request.json'
            if row['kind']=='transport_result' and row['data'].get('raw_body_base64') is not None:
                raw=base64.b64decode(row['data'].pop('raw_body_base64'),validate=True)
                files[prefix+'/raw_response.bin']=raw
                row['data'].pop('provider_object',None)
                row['data']['raw_response_member']=prefix+'/raw_response.bin'
            receipts.append(row)
        # Only scalar/status/usage/integrity fields from the completion; raw transport
        # bytes and dispatched request are present exactly once above.
        details=a.get('completion',{})
        allowed=('status','usable','model','expected_digest','proposal_origin','response_received',
                 'usage','input_integrity_status','prompt_budget','identity_failure',
                 'elapsed_generation_transport_seconds','timeout_diagnostic')
        files[prefix+'/receipt.json']=raw_json({'project':a['reservation']['project'],
            'project_attempt':a['reservation']['project_attempt'],'parent_state_id':a['reservation']['parent_state_id'],
            'reservation_payload_sha256':a['reservation']['payload_sha256'],'reservation_verification':a['reservation']['verification'],
            'provider_events':receipts,'completion':{k:details[k] for k in allowed if k in details},
            'decoded_focus':a.get('focus'),'classification':a.get('classification'),'outcome':a.get('outcome') or 'interrupted_unconfirmed'})
    return files


def export_review(target, *, report, audit, input_reference, state=None, implementation=None, failure_files=None):
    require(report['status'] not in (None,'OPEN'), 'review_requires_closed_or_failed_report')
    result=deepcopy(report);histories={};graphs={}
    for name,p in result.get('projects',{}).items():
        graphs[name]=p.pop('graph')
        histories[name]={'P0':p['P0'],'arms':{a:{'state_ids':d['state_ids'],'final_state_id':d['final_state_id']} for a,d in p['arms'].items()},
            'states':{sid:r.pop('state') for sid,r in p['states'].items()}}
    # Conditions and outcomes are never filtered to meet a byte target.
    scope={'supports':['all scheduled outcomes and last confirmed assignments','common Q_w/Q_old and both diagnostic comparisons',
            'selected child arithmetic from compact weighted graph','actual unique request/response integrity receipts'],
        'requires_full_audit':['complete candidate enumeration and best-in-focus selection','full native event/journal replay',
            'complete source/archive and successful test log inspection'],
        'omitted_categories':['unselected candidate bodies','original source archives and frozen extraction evidence',
            'prior evidence ZIPs','unchanged source trees','full successful logs','model weights and credentials'],
        'hashes_do_not_supply_missing_bytes':True,'no_hard_truncation_cap':True}
    references={**audit,'input_reference':input_reference,'omitted_member_mapping':{
        'complete_LLM_candidate_tables':'episode-ledger/attempt-<slot>.scan.json.gz in full audit',
        'complete_control_candidate_tables':'<project>/control.json in exact referenced immutable input ZIP',
        'original_P0s_and_source_excerpts':'<project>/input.json in immutable input ZIP',
        'closed_lexical_source_witnesses':'<project>/lexical.json in immutable input ZIP',
        'original_source_archives':'original-source/ in implementation full audit; original archive references retained in input provenance',
        'full_journal_provider_logs':'episode-ledger/episode.jsonl in full audit'},
        'scope':scope}
    summary=('# Weighted paired pilot AI review\n\n'
        +f"Status: **{report['status']}**. Scientific status: **{report.get('scientific_status','NOT_STARTED')}**.\n\n"
        +f"Published/source binding: `{report.get('binding',{}).get('published_sha','unavailable')}`. "
        +f"Observed generation starts in this report: {report.get('generation_starts',0)}.\n\n"
        +'Read SUMMARY.json, TABLES.md and ASSIGNMENT_HISTORY.json for every project, arm and scheduled outcome. '
        'The descriptive pair is last-confirmed Q_w_LLM minus Q_w_GRAPH. All favorable and unfavorable metric changes remain visible. '
        'No composite winner or generalized superiority is inferred. Mock responses are not live results.\n\n'
        +'Both arms use the frozen weighted problem, exact selector and resource ceilings; each follows its own confirmed states. '
        'Precomputed graph controls are verified historical deterministic computations, not a new replicate or free runtime work. '
        'Every admissible strictly positive exact Q_w gain remains eligible, however small.\n\n'
        +'The call evidence overlaps optimization and shared SM/ICP diagnostics. No held-out architecture-quality, isolated-history, '
        'fitting or deployment benefit is established. Live provider token fit remains unverified until the actual native integrity checks pass.\n\n'
        +'Selected operands alone cannot prove best-in-focus selection. Complete candidate tables, raw journal and full logs remain '
        'in the referenced audit/input. A hash identifies omitted bytes; it does not provide them.\n')
    if implementation:
        summary+='\nImplementation verdict: '+implementation.get('verdict','see implementation summary')+'\n'
    payload={'SUMMARY.md':summary.encode(),'SUMMARY.json':raw_json(result),'TABLES.md':tables(report).encode(),
        'ASSIGNMENT_HISTORY.json':raw_json(histories),'WEIGHTED_GRAPHS.json':raw_json(graphs),
        'PROTOCOL_SETTINGS.json':raw_json(report.get('declaration',{})),
        'FULL_AUDIT_REFERENCE.json':raw_json(references),'REVIEW_SCOPE.json':raw_json(scope),**provider_projection(state)}
    if implementation:
        info=deepcopy(implementation);diff=info.pop('diff',None)
        payload['IMPLEMENTATION_SUMMARY.json']=raw_json(info)
        if diff is not None:payload['IMPLEMENTATION.patch']=diff.encode()
    for n,b in (failure_files or {}).items():payload['failures/'+n]=b
    require(not any(n.endswith('.zip') for n in payload),'no_nested_review_archives')
    # Reject accidental unselected-table embeddings in this narrow projection.
    def inspect(value):
        if isinstance(value,dict):
            require('candidates' not in value,'full_candidates_in_review')
            for v in value.values():inspect(v)
        elif isinstance(value,list):
            for v in value:inspect(v)
    inspect(result);inspect(histories);inspect(graphs)
    receipt=archive_files(payload,target,'weighted-paired-AI-review-v1')
    return {k:v for k,v in receipt.items() if k!='members'}
