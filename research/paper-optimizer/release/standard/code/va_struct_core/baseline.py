"""Authenticated baseline readiness and detached saved-only capsules.

No input loading, graph reconstruction, evaluation, consumer invocation or study
resume. Capsule verification never follows historical absolute provenance paths.
"""
import argparse
import math
import os
import re
import stat
import sys
import traceback
import zipfile
from pathlib import Path, PurePosixPath
from va.common import decode, read, raw, sha, require
from va_k12.profile import check as profile_check
from consumer_runtime.steerdec.pilot_contracts import PilotConfig, PilotState
from . import CONDITION, core
from .storage import publish

REVISION = 'VA-BASELINE-READINESS-1'
LIMITS = 'Baseline availability only; no study, architectural-quality, promotion or downstream R2 qualification'


def identity(body):
    return dict(bytes=len(body), sha256=sha(body))


def safe_subject(name):
    require(isinstance(name,str) and re.fullmatch(r'[a-z][a-z0-9-]{0,95}',name), 'BASELINE_SAFE_SUBJECT')
    return name


def journal(body):
    require(not body or body.endswith(b'\n'), 'BASELINE_TORN_JOURNAL')
    return [decode(line) for line in body.splitlines()]


def authenticate(files, name, *, original_consumer):
    """Validate saved bytes only; source and portable modes have distinct claims."""
    m=decode(files['METHOD.json']);mh=sha(files['METHOD.json']);binding=m['inputs'][name]
    require(m['condition']==CONDITION and m['origin']=='CPU_STRUCTURAL', 'BASELINE_METHOD_CONDITION')
    require(m['selectors']['primary']=='MOD_PEAK_PRIMARY' and m['algorithm']['K']==list(core.KS)
            and m['algorithm']['epsilon']==core.EPS, 'BASELINE_SELECTOR_RECIPE')
    require(m['source_closure']['source/va_struct_core/core.py']==sha(Path(core.__file__).read_bytes()), 'BASELINE_SCIENTIFIC_CORE_CHANGED')
    require(sha(files['descriptor.json'])==binding['descriptor_sha256'] and
            sha(files['input-manifest.json'])==binding['manifest_sha256'] and
            sha(files['components.json'])==binding['components_sha256'], 'BASELINE_INPUT_BYTES')
    descriptor=decode(files['descriptor.json'])
    require(descriptor['subject_id']==name and descriptor['preparation_id']==binding['input_id'], 'BASELINE_DESCRIPTOR_IDENTITY')
    constraints=binding['constraints'];n=binding['N'];cap=binding['cap']
    require(n>=12 and cap==n//2 and constraints['min_mass']==1 and constraints['max_mass']==cap
            and constraints['k_min']==3 and constraints['k_max']==12 and constraints['additional']==[], 'BASELINE_UNSUPPORTED_PROFILE')
    profile_check(dict(constraints=constraints,consumption_profile=binding['consumption_profile']),3)
    require(binding['consumption_profile']['descriptor_sha256']==binding['descriptor_sha256'] and
            binding['consumption_profile']['input_id']==binding['input_id'], 'BASELINE_PROFILE_INPUT')
    components=decode(files['components.json'])
    require(len(components)==n and all(c['entity_mass']==1 and len(c['entity_ids'])==1 for c in components), 'BASELINE_COMPONENTS')
    population=sorted(c['entity_ids'][0] for c in components)
    require(len(set(population))==n and sha(raw(population))==binding['population_sha256'], 'BASELINE_POPULATION')
    events=journal(files['EVENTS.jsonl']);frozen=[e for e in events if e.get('kind')=='METHOD_FROZEN']
    require(len(frozen)==1 and frozen[0]['sha256']==mh, 'BASELINE_FROZEN_METHOD')
    label=name+'-PRIMARY';starts=[e for e in events if e.get('kind')=='BUILD_START' and e.get('label')==label]
    finished=[e for e in events if e.get('kind')=='BUILD_FINISH' and e.get('label')==label]
    require(len(starts)==len(finished)==1 and finished[0]['status']=='PASS' and
            starts[0]['ordinal']==finished[0]['ordinal'] and events.index(starts[0])<events.index(finished[0]), 'BASELINE_PRIMARY_BUILD_EVIDENCE')
    bank=decode(files['PRIMARY.json']);require(sha(files['PRIMARY.json'])==finished[0]['sha256'], 'BASELINE_BANK_DIGEST')
    cuts=bank['cuts'];require([c['K'] for c in cuts]==list(core.KS), 'BASELINE_COMPLETE_BANK')
    evidence=[]
    for cut in cuts:
        k=cut['K'];require(type(cut['modularity']) in (int,float) and math.isfinite(cut['modularity']), 'BASELINE_FINITE_MODULARITY')
        groups=core.canonical(cut['groups'])
        require(len(groups)==k and sorted(u for g in groups for u in g)==population and
                all(1<=len(g)<=cap for g in groups), 'BASELINE_CUT_COVERAGE_OR_CAP')
        require(sha(raw(groups))==cut['partition_identity'] and core.assignments(groups)==cut['assignments']
                and cut['sizes']==[len(g) for g in groups], 'BASELINE_PARTITION_IDENTITY')
        prefix=f'candidates/K{k:02d}/';pbody=files[prefix+'P0.jsonl'];sbody=files[prefix+'SEAL.json']
        p=decode(pbody);s=decode(sbody);state=p['validated_state'];cfg=p['validated_configuration'];lineage=p['lineage']
        require(p['record_hash']==sha(raw({a:b for a,b in p.items() if a!='record_hash'})) and s['record_hash']==p['record_hash']
                and s['P0_sha256']==sha(pbody), 'BASELINE_P0_SEAL_HASH')
        require(p['project']==name and p['origin']==p['arm']==s['origin']=='CPU_STRUCTURAL' and p['k']==k,
                'BASELINE_P0_SUBJECT_OR_K')
        require(lineage['method_sha256']==mh and lineage['descriptor_sha256']==binding['descriptor_sha256'] and
                lineage['condition']==CONDITION and lineage['consumption_profile']==binding['consumption_profile'], 'BASELINE_P0_LINEAGE')
        assignment_hash=sha(raw(cut['assignments']))
        require(state['assignments']==cut['assignments'] and lineage['assignment_sha256']==s['assignment_sha256']==assignment_hash,
                'BASELINE_ASSIGNMENT')
        require(state['preparation_id']==binding['input_id'] and cfg['entity_ids']==population and cfg['num_services']==k
                and cfg['service_ids']==[f'S{i:02d}' for i in range(1,k+1)] and cfg['constraints']==constraints['additional']
                and p['catalog']==[dict(id=x) for x in cfg['service_ids']], 'BASELINE_CONFIGURATION')
        verified_state=PilotState.from_candidate(binding['input_id'],state['assignments'],PilotConfig.from_dict(cfg))
        require(verified_state.state_id==state['state_id']==s['state_id'], 'BASELINE_STATE_ID')
        require(s['downstream_R2_qualified'] is False and lineage['model_starts']==lineage['R2_starts']==0, 'BASELINE_CLAIM_SCOPE')
        receipt=s['consumer_receipt']
        require(receipt['returncode']==0 and receipt['data_only'] is True and receipt['descriptor_sha256']==binding['descriptor_sha256']
                and isinstance(receipt['output_sha256'],str) and len(receipt['output_sha256'])==64, 'BASELINE_CONSUMER_RECEIPT')
        if original_consumer:
            bound=decode(files[prefix+'consumer/bind.json'])
            require(sha(files[prefix+'consumer/bind.json'])==receipt['output_sha256'] and
                    decode(files[prefix+'consumer/bind-receipt.json'])==receipt, 'BASELINE_BIND_BYTES')
            require(bound['project']==name and bound['origin']=='EXPLICIT_CALLER_ASSIGNMENT' and
                    bound['snapshot']['input']['original']['parent']==state and bound['metric_view']['configuration']==cfg,
                    'BASELINE_BIND_STATE')
            require(decode(files[prefix+'consumer/assignment.json'])==cut['assignments'] and
                    decode(files[prefix+'consumer/configuration.json'])==cfg, 'BASELINE_BIND_REQUEST')
        evidence.append(dict(K=k,partition_identity=cut['partition_identity'],assignment_sha256=assignment_hash,
            P0=identity(pbody),SEAL=identity(sbody),record_hash=p['record_hash'],state_id=state['state_id'],
            consumer_output_sha256=receipt['output_sha256'],consumer_receipt_sha256=sha(raw(receipt))))
    selection=core.select(cuts);selected=next(x for x in evidence if x['K']==selection['K'])
    return dict(schema=REVISION,subject=name,origin='CPU_STRUCTURAL',condition=CONDITION,baseline_status='READY',
        METHOD=identity(files['METHOD.json']),scientific_source_identity=m['source_closure'],input_identity=binding,
        primary_bank=identity(files['PRIMARY.json']),supported_K=list(core.KS),selection=selection,
        candidate_seals=evidence,selected=selected,exported_pair=dict(P0=selected['P0'],SEAL=selected['SEAL']),
        consumer_provenance='All original per-cut bind bytes checked at source; capsule contains their sealed historical receipts only',
        study_status='NOT_ASSERTED_BY_READINESS',automatic_promotion=False,downstream_R2_qualified=False,claim_limits=LIMITS)


def source_files(root,name):
    root=Path(root);m=read(root/'METHOD.json');descriptor=Path(m['inputs'][name]['descriptor'])
    files={n:(root/n).read_bytes() for n in ('METHOD.json','EVENTS.jsonl')}
    files['PRIMARY.json']=(root/'builds'/(name+'-PRIMARY.json')).read_bytes()
    files['descriptor.json']=descriptor.read_bytes();files['input-manifest.json']=(descriptor.parent/'manifest.json').read_bytes()
    component_path=(descriptor.parent/read(descriptor)['roles']['components']).resolve()
    require(component_path.is_relative_to(descriptor.parent.resolve()),'BASELINE_COMPONENT_PATH')
    files['components.json']=component_path.read_bytes()
    for k in core.KS:
        folder=root/'candidates'/f'{name}-K{k:02d}'
        for n in ('P0.jsonl','SEAL.json','consumer/bind.json','consumer/bind-receipt.json','consumer/assignment.json','consumer/configuration.json'):
            files[f'candidates/K{k:02d}/'+n]=(folder/n).read_bytes()
    return files


def selected_state(root,name,files,ready):
    folder=Path(root)/'selected'/name;present=[]
    for n in ('P0.jsonl','SEAL.json'):
        p=folder/n
        if p.exists():
            require(p.read_bytes()==files[f"candidates/K{ready['selection']['K']:02d}/"+n], 'BASELINE_SELECTED_CONFLICT:'+n)
            present.append(n)
    marker=folder/'BASELINE_READY.json'
    if marker.exists():
        require(len(present)==2 and read(marker)==ready, 'BASELINE_READY_RECORD_CONFLICT')
        return 'READY_RECORD_AUTHENTICATED'
    return 'ABSENT' if not present else 'PARTIAL_PAIR_NOT_READY' if len(present)==1 else 'PAIR_WITHOUT_READINESS_RECORD'


def publish_selected(root,name):
    """Called only after the runner's all-primary-seals barrier; marker last."""
    safe_subject(name);files=source_files(root,name);ready=authenticate(files,name,original_consumer=True)
    selected_state(root,name,files,ready);folder=Path(root)/'selected'/name
    prefix=f"candidates/K{ready['selection']['K']:02d}/"
    for n in ('P0.jsonl','SEAL.json'):
        body=files[prefix+n];value=decode(body)
        require(raw(value)==body, 'BASELINE_CANDIDATE_CANONICAL_BYTES')
        publish(folder/n,value);require((folder/n).read_bytes()==body,'BASELINE_SELECTED_READBACK')
    publish(folder/'BASELINE_READY.json',ready)
    require(selected_state(root,name,files,ready)=='READY_RECORD_AUTHENTICATED','BASELINE_READY_READBACK')
    return ready


def resolve_source(root,m,name):
    if name in m['inputs']:return root,'EXTENSION' if m.get('cohort_extension') else 'PRIMARY'
    inherited=m.get('inherited',{})
    require(name in inherited.get('subjects',[]),'BASELINE_SUBJECT_NOT_IN_LINEAGE')
    origin=Path(inherited['root']).resolve();body=(origin/'METHOD.json').read_bytes()
    require(sha(body)==inherited['method_sha256'] and body==inherited['inherited_method_utf8'].encode(), 'BASELINE_INHERITED_METHOD')
    require(name in decode(body)['inputs'],'BASELINE_INHERITED_SUBJECT')
    return origin,'INHERITED'


def inspect(root, *, subjects=None, expected_method_sha256=None):
    root=Path(root).resolve();body=(root/'METHOD.json').read_bytes();m=decode(body)
    if expected_method_sha256:require(sha(body)==expected_method_sha256,'BASELINE_EXPECTED_METHOD')
    requested=list(subjects) if subjects is not None else list(m.get('inherited',{}).get('subjects',[]))+list(m['inputs'])
    require(requested and len(set(requested))==len(requested),'BASELINE_REQUESTED_COHORT')
    for name in requested:safe_subject(name)
    rows=[];payloads={};roots={root}
    # Protect every declared source, including missing or unrequested subjects.
    roots.update(Path(v['descriptor']).parent.resolve() for v in m['inputs'].values())
    if m.get('inherited'):
        roots.add(Path(m['inherited']['root']).resolve())
        inherited=decode(m['inherited']['inherited_method_utf8'])
        roots.update(Path(v['descriptor']).parent.resolve() for v in inherited['inputs'].values())
    for name in requested:
        try:
            origin,scope=resolve_source(root,m,name);roots.add(origin)
            files=source_files(origin,name);ready=authenticate(files,name,original_consumer=True)
            publication=selected_state(origin,name,files,ready)
            rows.append(dict(subject=name,scope=scope,availability='AVAILABLE',source_root=str(origin),source_publication=publication,
                readiness_provenance='ORIGINAL_READY_RECORD' if publication=='READY_RECORD_AUTHENTICATED' else 'DERIVED_FROM_AUTHENTICATED_CANDIDATES',
                readiness=ready,optional_study_status='UNKNOWN_NOT_ASSESSED',original_activity_counts=None))
            payloads[name]=files
            roots.add(Path(m['inputs'][name]['descriptor']).parent.resolve() if name in m['inputs'] else Path(decode(files['METHOD.json'])['inputs'][name]['descriptor']).parent.resolve())
        except Exception as exc:
            rows.append(dict(subject=name,availability='UNAVAILABLE',optional_study_status='UNKNOWN_NOT_ASSESSED',original_activity_counts=None,
                error=dict(type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())))
    out=dict(schema=REVISION,request_METHOD=identity(body),exporter=identity(Path(__file__).read_bytes()),requested_subjects=requested,coverage='COMPLETE' if all(r['availability']=='AVAILABLE' for r in rows) else 'PARTIAL',
             subjects=rows,study_status='NOT_ASSESSED',delivery_status='NOT_REQUESTED',claim_limits=LIMITS)
    return out,payloads,roots


def safe_member(name):
    path=PurePosixPath(name)
    require(bool(name) and not path.is_absolute() and '\\' not in name and ':' not in name and
            all(p not in ('','.','..') and not p.endswith(('.', ' ')) for p in name.split('/')), 'BASELINE_UNSAFE_MEMBER')
    return name


def verify_capsule(path, *, expected_sha256=None):
    path=Path(path);body=path.read_bytes()
    if expected_sha256:require(sha(body)==expected_sha256,'BASELINE_CAPSULE_EXPECTED_HASH')
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len({n.casefold() for n in names}), 'BASELINE_DUPLICATE_MEMBER')
        for entry in z.infolist():
            safe_member(entry.filename);require(not stat.S_ISLNK(entry.external_attr>>16),'BASELINE_SYMLINK_MEMBER')
        require(z.testzip() is None,'BASELINE_ZIP_CRC');manifest=decode(z.read('MANIFEST.json'))
        entries=manifest['files'];require(len(entries)==len({e['path'].casefold() for e in entries}), 'BASELINE_MANIFEST_DUPLICATE')
        require(set(names)=={'MANIFEST.json'}|{e['path'] for e in entries},'BASELINE_MANIFEST_COVERAGE')
        files={e['path']:z.read(e['path']) for e in entries}
        for e in entries:require(identity(files[e['path']])=={k:e[k] for k in ('bytes','sha256')},'BASELINE_MEMBER_DIGEST:'+e['path'])
        index=decode(files['INDEX.json']);require(index['schema']==REVISION,'BASELINE_CAPSULE_SCHEMA')
        request_body=files[index['request_method_member']];request_method=decode(request_body)
        require(identity(request_body)==index['request_METHOD'],'BASELINE_CAPSULE_REQUEST_METHOD')
        require(bool(index['subjects']) and index['requested_subjects']==[r['subject'] for r in index['subjects']] and
                len(set(index['requested_subjects']))==len(index['subjects']), 'BASELINE_CAPSULE_COHORT')
        for row in index['subjects']:
            safe_subject(row['subject'])
            require(row['availability'] in ('AVAILABLE','UNAVAILABLE'),'BASELINE_CAPSULE_AVAILABILITY')
            if row['availability']!='AVAILABLE':continue
            name=safe_subject(row['subject']);mapping=row['files']
            source={logical:files[member] for logical,member in mapping.items()}
            if name in request_method['inputs']:
                require(source['METHOD.json']==request_body and row['scope']==('EXTENSION' if request_method.get('cohort_extension') else 'PRIMARY'), 'BASELINE_CAPSULE_LOCAL_SCOPE')
            else:
                inherited=request_method['inherited']
                require(name in inherited['subjects'] and row['scope']=='INHERITED' and
                        source['METHOD.json']==inherited['inherited_method_utf8'].encode() and
                        sha(source['METHOD.json'])==inherited['method_sha256'],'BASELINE_CAPSULE_INHERITED_SCOPE')
            ready=authenticate(source,name,original_consumer=False)
            require(ready==decode(files[row['readiness_member']]),'BASELINE_CAPSULE_READINESS')
            require(ready==row['readiness'],'BASELINE_CAPSULE_INDEX_READINESS')
        expected='COMPLETE' if all(r['availability']=='AVAILABLE' for r in index['subjects']) else 'PARTIAL'
        require(index['coverage']==expected,'BASELINE_CAPSULE_COVERAGE_STATUS')
    return dict(schema=REVISION,delivery_status='VERIFIED',coverage=expected,requested_subjects=index['requested_subjects'],
        capsule=identity(body),verification_scope='Contained original METHOD/input/bank/P0/SEAL bytes and unchanged selector; original bind bytes checked at source, historical sealed receipt only in capsule',
        original_source_paths_accessed=False,study_status='NOT_ASSESSED',claim_limits=LIMITS)


def write_new(path,body):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
    require(path.read_bytes()==body,'BASELINE_DELIVERY_READBACK:'+str(path))


def export(root, output, *, subjects=None, expected_method_sha256=None):
    index,sets,protected=inspect(root,subjects=subjects,expected_method_sha256=expected_method_sha256)
    output=Path(output).absolute();resolved=output.resolve()
    require(not output.exists() and not output.is_symlink(), 'BASELINE_OUTPUT_COLLISION')
    require(not any(resolved.is_relative_to(p) or p.is_relative_to(resolved) for p in protected), 'BASELINE_IN_PLACE_OUTPUT')
    require(not any(p.is_symlink() or p.is_junction() for p in [output,*output.parents]),'BASELINE_OUTPUT_LINK')
    output.mkdir(parents=True,exist_ok=False)
    try:
        request_body=(Path(root)/'METHOD.json').read_bytes()
        require(identity(request_body)==index['request_METHOD'],'BASELINE_REQUEST_CHANGED')
        request_member='objects/'+sha(request_body)+'.json'
        members={request_member:request_body};dedup={sha(request_body):request_member}
        index['request_method_member']=request_member
        for row in index['subjects']:
            if row['availability']!='AVAILABLE':continue
            name=row['subject'];mapping={}
            for logical,body in sets[name].items():
                if '/consumer/' in logical:continue
                key=sha(body)
                if key not in dedup:
                    member='objects/'+key+'.json';members[member]=body;dedup[key]=member
                mapping[logical]=dedup[key]
            row['files']=mapping;row['readiness_member']='readiness/'+name+'.json'
            members[row['readiness_member']]=raw(row['readiness'])
        index['delivery_status']='CAPSULE_CONTENT_PREPARED'
        members['INDEX.json']=raw(index)
        members['README.md']=(f'# Saved baseline capsule\n\nRequested coverage: {index["coverage"]}.\n\n'+LIMITS+
            '. Original absolute paths are provenance only. Verify with va_struct_core.baseline verify. '
            'Consumer bind output bytes are not included; their authenticated original receipts are retained in SEAL.\n').encode()
        manifest=dict(schema=REVISION,files=[dict(path=n,**identity(b)) for n,b in sorted(members.items())])
        # Expose exact selected pairs as convenient files without duplicating them in the ZIP.
        for row in index['subjects']:
            if row['availability']=='AVAILABLE':
                prefix=f"candidates/K{row['readiness']['selection']['K']:02d}/"
                for name in ('P0.jsonl','SEAL.json'):
                    write_new(output/'selected'/row['subject']/name,sets[row['subject']][prefix+name])
                write_new(output/'selected'/row['subject']/'BASELINE_READY.json',raw(row['readiness']))
        capsule=output/'baseline.zip'
        with zipfile.ZipFile(capsule,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for n,b in sorted({**members,'MANIFEST.json':raw(manifest)}.items()):
                info=zipfile.ZipInfo(n,(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,b)
        verified=verify_capsule(capsule)
        write_new(output/'INDEX.json',raw(index));write_new(output/'VERIFIED.json',raw(verified))
        return verified
    except Exception as primary:
        error=dict(delivery_status='FAILED',baseline_availability=index['coverage'],error=type(primary).__name__+': '+str(primary),traceback=traceback.format_exc())
        try:write_new(output/'EXPORT_ERROR.json',raw(error))
        except Exception as secondary:raise ExceptionGroup('Baseline delivery failed; diagnostic also failed',[primary,secondary])
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('inspect','export','verify'))
    parser.add_argument('--root',type=Path);parser.add_argument('--output',type=Path);parser.add_argument('--capsule',type=Path)
    parser.add_argument('--subjects',nargs='+');parser.add_argument('--expected-method-sha256');parser.add_argument('--expected-sha256')
    a=parser.parse_args()
    if a.command=='verify':require(a.capsule is not None,'BASELINE_CAPSULE_REQUIRED');out=verify_capsule(a.capsule,expected_sha256=a.expected_sha256)
    else:
        require(a.root is not None,'BASELINE_ROOT_REQUIRED')
        if a.command=='inspect':out=inspect(a.root,subjects=a.subjects,expected_method_sha256=a.expected_method_sha256)[0]
        else:
            require(a.output is not None,'BASELINE_OUTPUT_REQUIRED')
            out=export(a.root,a.output,subjects=a.subjects,expected_method_sha256=a.expected_method_sha256)
    print(raw(out).decode(),end='',flush=True)
    if out['coverage']!='COMPLETE':raise SystemExit(2)


if __name__=='__main__':main()
