"""Opt-in single-subject baseline creation; historical full-study routes unchanged."""
import argparse
import importlib.util
import os
import stat
import sys
import time
import traceback
import uuid
import zipfile
from pathlib import Path
from va.common import read,raw,sha,require
from va.evidence import constraints
from va_k12.profile import effective
from prepared.parser_b import consumer as prepared
from . import CONDITION,core,storage,baseline,runner

PROFILE='BASELINE_ONLY_V1'
BUDGET=dict(primary_hierarchies=1,primary_cuts=10,consumer_seal_boundaries=10,
            per_build_wall_seconds=120,consumer_timeout_seconds=600,run_wall_seconds=3600,
            enforcement='Core deadline checked between merges; consumer subprocess.run timeout enforced; overall deadline checked between stages, not a hard process kill')
OPTIONAL=('external_evaluation','comparison','references','repeats','perturbations','sidecar','source_review','full_study_report','model','R2')


def code_bindings():
    paths=set(runner.HERE.glob('*.py'))
    for name in ('va','va_k12'):paths.update((runner.MAINTAINED/'source'/name).glob('*.py'))
    paths.add(Path(prepared.__file__))
    return {p.relative_to(runner.MAINTAINED).as_posix():sha(p.read_bytes()) for p in sorted(paths)}


def input_metadata(descriptor,subject,descriptor_sha256,manifest_sha256):
    """Hash/authenticate published bytes and pure metadata; never build a graph."""
    descriptor=Path(descriptor).resolve(strict=True);root=descriptor.parent
    require(descriptor.name=='veriarch-input.json','DECLARED_PREPARED_DESCRIPTOR_REQUIRED')
    require(sha(descriptor.read_bytes())==descriptor_sha256,'EXPECTED_DESCRIPTOR_HASH')
    require(sha((root/'manifest.json').read_bytes())==manifest_sha256,'EXPECTED_MANIFEST_HASH')
    d=prepared.verify_manifest(root);baseline.safe_subject(subject)
    require(d['schema']=='veriarch-java-b-input-v1' and d['universe_mode']=='B_FULL_SOURCE_TYPES_V1' and d['subject_id']==subject,'PUBLISHED_SUBJECT_PROFILE')
    scientific=d['scientific_binding']
    require(d['preparation_id']=='parser-b:'+prepared.digest(scientific),'PREPARATION_IDENTITY')
    members=read(root/'manifest.json')['members']
    require(members[d['roles']['facts']]['sha256']==scientific['facts_sha256'] and
            members[d['roles']['source_index']]['sha256']==scientific['source_index_sha256'] and
            prepared.digest(read(prepared.member(root,d['roles']['profile'])))==scientific['profile_sha256'],'SCIENTIFIC_INPUT_IDENTITY')
    consumer=prepared.member(root,d['roles']['consumer'])
    # A published consumer can be newer than the preparation template. Its own
    # trusted manifest binding is authoritative; never replace it with a template.
    require(prepared.identity(consumer)==members[d['roles']['consumer']],'BOUND_ORIGINAL_CONSUMER_REQUIRED')
    runtime=runner.MAINTAINED/'source/consumer_runtime';binding=read(prepared.member(root,d['roles']['runtime_binding']))
    require(binding['schema']=='veriarch-java-runtime-binding-v1' and binding['members'],'RUNTIME_BINDING_REQUIRED')
    for name,expected in binding['members'].items():require(prepared.identity(prepared.member(runtime,name))==expected,'CONSUMER_RUNTIME_CHANGED:'+name)
    require(importlib.util.find_spec('numpy') is not None,'EXISTING_NUMPY_REQUIRED_NO_INSTALL')
    context=read(prepared.member(root,d['roles']['context']));config=context['configuration']
    atoms=read(prepared.member(root,d['roles']['components']));axis=sorted(config['entity_ids'])
    require(context['preparation_id']==d['preparation_id'],'CONTEXT_PREPARATION_IDENTITY')
    require(len(axis)>=12 and len(set(axis))==len(axis)==len(atoms) and
            all(a['entity_mass']==1 and len(a['entity_ids'])==1 for a in atoms) and
            sorted(e for a in atoms for e in a['entity_ids'])==axis and
            len({a['component_id'] for a in atoms})==len(atoms),'UNSUPPORTED_SINGLETON_UNIT_TYPE_PROFILE')
    base=constraints(config,atoms,d['future_profile'])
    require(base['additional']==[] and base['min_mass']==1 and base['max_mass']==len(axis)//2 and base['maximum_mass_denominator']==2,'UNSUPPORTED_CAP_OR_CONSTRAINTS')
    profile=effective(dict(input_id=d['preparation_id'],constraints=base),descriptor)
    return dict(descriptor=str(descriptor),descriptor_sha256=descriptor_sha256,manifest_sha256=manifest_sha256,
        input_id=d['preparation_id'],N=len(axis),cap=len(axis)//2,population_sha256=sha(raw(axis)),
        constraints=profile['constraints'],consumption_profile=profile['consumption_profile'],members=members,
        consumer=dict(path=str(consumer),**prepared.identity(consumer)),runtime_binding=binding,
        metadata_support='SUPPORTED',graph_support='UNKNOWN_NOT_CHECKED',
        graph_role='Construction requires D_eval reconstructed from published invocation facts, including eligible constructor calls; prepared G and METHOD_CALL-only D do not establish support')


def safe_output(path,descriptor):
    path=Path(path).absolute();protected=Path(descriptor).absolute().parent.resolve()
    require('..' not in path.parts,'UNSAFE_OUTPUT_TRAVERSAL')
    require(not any(p.is_symlink() or p.is_junction() for p in [path,*path.parents]),'UNSAFE_OUTPUT_LINK')
    resolved=path.resolve()
    require(not resolved.is_relative_to(protected) and not protected.is_relative_to(resolved),'UNSAFE_OUTPUT_INPUT_OVERLAP')
    require(path.parent.is_dir(),'OUTPUT_PARENT_REQUIRED')
    return path


def storage_probe(folder):
    value=dict(profile=PROFILE,probe='actual local write/fsync/hard-link/readback')
    storage.publish(folder/'probe.json',value)
    require(read(folder/'probe.json')==value and not (folder/'probe.json.part').exists(),'PUBLISHER_PREFLIGHT')
    return dict(status='SUPPORTED',primitive=value['probe'],scope='This filesystem and current permissions only; no elevation or storage fallback')


def graph_support(data):
    g=core.affinity(data['nodes'],data['pairs'])
    require(g['W']>0,'UNSUPPORTED_ZERO_CALL_AFFINITY')
    groups,deferred,_=core.attach(g,data['typed'],data['e']['constraints']['max_mass'])
    require(len(groups)>=12 and all(1<=len(x)<=data['e']['constraints']['max_mass'] for x in groups),'UNSUPPORTED_WORKING_CLUSTERS')
    return dict(status='SUPPORTED',W=g['W'],working_clusters=len(groups),deferred=len(deferred),view='D_eval')


def verify_report(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len({n.casefold() for n in names}),'REPORT_DUPLICATE_MEMBER')
        for info in z.infolist():baseline.safe_member(info.filename);require(not stat.S_ISLNK(info.external_attr>>16),'REPORT_SYMLINK')
        require(z.testzip() is None,'REPORT_CRC');m=__import__('json').loads(z.read('MANIFEST.json'))
        require(len(m['files'])==len({x['path'].casefold() for x in m['files']}),'REPORT_MANIFEST_DUPLICATE')
        require(set(names)=={'MANIFEST.json'}|{e['path'] for e in m['files']},'REPORT_MANIFEST_COVERAGE')
        for e in m['files']:require(baseline.identity(z.read(e['path']))=={k:e[k] for k in ('bytes','sha256')},'REPORT_MEMBER_CHANGED:'+e['path'])
    return dict(status='VERIFIED',path=str(Path(path).resolve()),**baseline.identity(Path(path).read_bytes()),members=len(names))


def compact_report(root,state):
    """No legacy reporter and no nested capsule or duplicate primary banks."""
    delivery=root/'delivery';delivery.mkdir(exist_ok=True)
    members={'STATUS.json':raw(state),'REPORT.md':(
        '# Baseline-only execution\n\nProfile: '+PROFILE+'\n\nOutcome: '+state['outcome']+
        '\n\nBaseline availability: '+state['baseline_status']+'; baseline delivery: '+state['delivery_status']+
        '. Optional work: NOT_SCHEDULED.\n\nSee STATUS.json for charged versus entered versus returned stages, missing evidence and original tracebacks. '
        'A baseline is not architectural approval, scientific-study completion or downstream R2 qualification. '
        'The separate verified baseline capsule, when present, is referenced by exact hash rather than nested here. '
        'This report content does not claim its own post-close verification; that receipt is external.\n').encode()}
    for name in ('METHOD.json','EVENTS.jsonl'):
        p=root/'run'/name
        if p.is_file():members[name]=p.read_bytes()
    for name in ('INDEX.json','VERIFIED.json'):
        p=delivery/'baseline'/name
        if p.is_file():members['baseline/'+name]=p.read_bytes()
    manifest=dict(schema=PROFILE,files=[dict(path=n,**baseline.identity(b),role='Execution evidence or derived summary') for n,b in sorted(members.items())])
    path=delivery/'report for chatgpt.zip'
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted({**members,'MANIFEST.json':raw(manifest)}.items()):z.writestr(n,b)
    return verify_report(path)


def execute(output,descriptor,subject,descriptor_sha256,manifest_sha256,expected_source_sha256=None):
    start=time.monotonic();root=None;run=None;first=None;processes=[]
    state=dict(profile=PROFILE,condition=CONDITION,requested_subjects=[subject],requested_output=str(output),
        source_identity=None,input_identity=None,phase='OUTPUT_PREFLIGHT',outcome='INCOMPLETE',coverage='INCOMPLETE',
        metadata_support='UNKNOWN_NOT_CHECKED',graph_support='UNKNOWN_NOT_CHECKED',baseline_status='NOT_ESTABLISHED',
        delivery_status='NOT_REQUESTED',report_status='NOT_VERIFIED',optional_work={k:'NOT_SCHEDULED' for k in OPTIONAL},
        stages={},errors=[],consumer_process_attempts=processes,automatic_promotion=False,downstream_R2_qualified=False,
        activity_scope='CURRENT_INVOCATION_ONLY',prior_attempt_accounting=dict(status='UNKNOWN_NOT_ASSESSED',counts=None),
        budget=BUDGET,interpreter=dict(executable=sys.executable,version=sys.version,platform=sys.platform),
        accounting_scope='Stage calls are dispatch entries, not inferred consumer/evaluator totals. A durable START without an outcome remains charged with invocation/return unknown on disk. No redispatch mode exists.')
    state['stages']={k:dict(charged_attempts=0,calls_entered=0,returns_observed=0,completed=0,status='NOT_STARTED')
        for k in ('INPUT_METADATA','STORAGE_PREFLIGHT','PROCESS_GUARD','INPUT_LOAD','GRAPH_SUPPORT','PRIMARY_BUILD','SEAL','READINESS','BASELINE_EXPORT')}
    state['activity']=dict(hierarchy_calls_entered=0,hierarchy_returns_observed=0,seal_boundary_calls_entered=0,
        seal_returns_observed=0,optional_evaluator_calls=0,model_starts=0,R2_starts=0)
    def stage(name,fn):
        state['phase']=name
        require(time.monotonic()-start<=BUDGET['run_wall_seconds'],'COOPERATIVE_RUN_DEADLINE')
        row=state['stages'].setdefault(name,dict(charged_attempts=0,calls_entered=0,returns_observed=0,completed=0,status='NOT_STARTED'))
        row['charged_attempts']+=1;row['status']='STARTED';t=time.monotonic()
        runner.journal(run,dict(kind='PROFILE_STAGE_START',stage=name,ordinal=row['charged_attempts'],calls_entered=None,outcome='UNKNOWN_UNTIL_FINISH'))
        try:
            row['calls_entered']+=1;result=fn();row['returns_observed']+=1
            runner.journal(run,dict(kind='PROFILE_STAGE_FINISH',stage=name,ordinal=row['charged_attempts'],status='PASS'))
            row['completed']+=1;row['status']='COMPLETE';return result
        except BaseException as exc:
            row['status']='UNKNOWN_INTERRUPTED' if not isinstance(exc,Exception) else 'FAILED'
            raise
        finally:row['wall_seconds']=row.get('wall_seconds',0)+time.monotonic()-t
    try:
        requested=safe_output(output,descriptor);require(not requested.exists(),'FRESH_OUTPUT_REQUIRED_NO_REDISPATCH')
        requested.mkdir();root=requested;run=root/'run';run.mkdir()
        state['prior_attempt_accounting']=dict(status='NO_PRIOR_OUTPUT_ROOT',counts=0)
        require(sys.version_info>=(3,12) and Path(sys.executable).is_file(),'EXISTING_PYTHON_312_REQUIRED')
        state['interpreter']['identity']=prepared.identity(Path(sys.executable))
        source=code_bindings();state['source_identity']=dict(sha256=sha(raw(source)),files=source)
        if expected_source_sha256:require(sha(raw(source))==expected_source_sha256,'EXPECTED_PROFILE_SOURCE')
        state['input_identity']=stage('INPUT_METADATA',lambda:input_metadata(descriptor,subject,descriptor_sha256,manifest_sha256))
        state['metadata_support']='SUPPORTED'
        state['storage_preflight']=stage('STORAGE_PREFLIGHT',lambda:storage_probe(root/'preflight'))
        stage('PROCESS_GUARD',lambda:runner.guard_consumers([descriptor],processes))
        data=stage('INPUT_LOAD',lambda:storage.load(descriptor))
        state['graph_support']=stage('GRAPH_SUPPORT',lambda:graph_support(data))
        binding=runner.identity(data);meta=state['input_identity']
        require(all(binding[k]==meta[k] for k in ('descriptor_sha256','manifest_sha256','input_id','N','cap','population_sha256','constraints','consumption_profile')),'LOADED_INPUT_CHANGED')
        require(code_bindings()==source,'PROFILE_SOURCE_CHANGED_BEFORE_FREEZE')
        method=dict(execution_profile=PROFILE,requested_subjects=[subject],condition=CONDITION,origin='CPU_STRUCTURAL',
            inputs={subject:dict(descriptor=str(Path(descriptor).resolve()),**binding)},published_input=meta,
            source_closure=source,budget=BUDGET,optional_work=state['optional_work'],graph_support=state['graph_support'],
            algorithm=dict(K=list(core.KS),epsilon=core.EPS,recipe='Unchanged va_struct_core.core source identity; no algorithm override'),
            selectors=dict(primary='MOD_PEAK_PRIMARY',secondary='NOT_SCHEDULED'),automatic_promotion=False)
        state['phase']='METHOD_FREEZE'
        mh=storage.publish(run/'METHOD.json',method);runner.journal(run,dict(kind='METHOD_FROZEN',sha256=mh))
        def build():
            label=subject+'-PRIMARY';runner.journal(run,dict(kind='BUILD_START',label=label,ordinal=1))
            state['activity']['hierarchy_calls_entered']+=1
            bank=core.build(data['nodes'],data['pairs'],data['typed'],binding['cap'],timeout_seconds=BUDGET['per_build_wall_seconds'])
            state['activity']['hierarchy_returns_observed']+=1
            require([c['K'] for c in bank['cuts']]==list(core.KS),'COMPLETE_PRIMARY_BANK_REQUIRED')
            for c in bank['cuts']:storage.host_validate(data,c)
            digest=storage.publish(run/'builds'/(label+'.json'),bank)
            runner.journal(run,dict(kind='BUILD_FINISH',label=label,ordinal=1,status='PASS',sha256=digest))
            return bank
        bank=stage('PRIMARY_BUILD',build)
        def seal(c):
            state['activity']['seal_boundary_calls_entered']+=1
            result=storage.seal(data,c,run/'candidates'/f'{subject}-K{c["K"]:02d}',mh)
            state['activity']['seal_returns_observed']+=1;return result
        for c in bank['cuts']:stage('SEAL',lambda c=c:seal(c))
        runner.journal(run,dict(kind='ALL_PRIMARY_CUTS_SEALED_BEFORE_SELECTION_OR_SCORING',count=10))
        ready=stage('READINESS',lambda:baseline.publish_selected(run,subject))
        state['baseline_status']='READY';state['coverage']='COMPLETE';state['selected']=ready['selected']
        state['delivery_status']='STARTED'
        state['baseline_delivery']=stage('BASELINE_EXPORT',lambda:baseline.export(run,root/'delivery/baseline',subjects=[subject],expected_method_sha256=mh))
        require(state['baseline_delivery']['coverage']=='COMPLETE' and state['baseline_delivery']['delivery_status']=='VERIFIED','REQUESTED_BASELINE_DELIVERY_INCOMPLETE')
        state['delivery_status']='VERIFIED';state['outcome']='BASELINE_DELIVERED_REPORT_PENDING'
    except BaseException as exc:
        first=exc;state['outcome']='FAILED';state['errors'].append(dict(phase=state['phase'],type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()))
        if isinstance(exc,FileNotFoundError):state['support_failure']='MISSING_INPUT_OR_PATH'
        elif 'UNSUPPORTED_' in str(exc):state['support_failure']='UNSUPPORTED'
        else:state['support_failure']='TECHNICAL_OR_INTEGRITY_FAILURE'
        if state['delivery_status']=='STARTED':state['delivery_status']='FAILED'
        # A marker committed just before an exception is authenticated, never inferred.
        if run is not None and (run/'selected'/subject/'BASELINE_READY.json').is_file():
            try:
                ix=baseline.inspect(run,subjects=[subject])[0];r=ix['subjects'][0]
                if r.get('source_publication')=='READY_RECORD_AUTHENTICATED':state['baseline_status']='READY';state['selected']=r['readiness']['selected'];state['coverage']='COMPLETE'
            except Exception as secondary:state['errors'].append(dict(phase='READINESS_INSPECTION',message=str(secondary),traceback=traceback.format_exc()))
        traceback.print_exc(file=sys.stderr)
    state['wall_seconds_before_report']=time.monotonic()-start
    try:
        if root is None:
            # Refusal never writes into a previous root. An adjacent fresh diagnostic
            # root is used only after the same safety checks; otherwise stderr survives.
            parent=Path(output).absolute().parent
            fallback=parent/(Path(output).name+'.refusal-'+uuid.uuid4().hex)
            try:safe_output(fallback,descriptor)
            except Exception:fallback=safe_output(Path.cwd()/('baseline-only-refusal-'+uuid.uuid4().hex),descriptor)
            fallback.mkdir();root=fallback
        state['phase_before_report']=state['phase'];state['phase']='COMPACT_REPORT'
        baseline.write_new(root/'OPERATION.json',raw(state))
        receipt=compact_report(root,state)
        baseline.write_new(root/'delivery/REPORT_VERIFIED.json',raw(receipt))
        state['report_status']='VERIFIED';state['report']=receipt
        if first is None:state['outcome']='BASELINE_ONLY_COMPLETE'
    except BaseException as secondary:
        state['report_status']='FAILED';state['outcome']='FAILED'
        state['errors'].append(dict(phase='COMPACT_REPORT',type=type(secondary).__name__,message=str(secondary),traceback=traceback.format_exc()))
        if first is not None:traceback.print_exception(first,file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return state,1
    return state,1 if first is not None else 0


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('run','inspect-input','verify-report'))
    p.add_argument('--descriptor',type=Path);p.add_argument('--subject');p.add_argument('--expected-descriptor-sha256');p.add_argument('--expected-manifest-sha256')
    p.add_argument('--expected-source-sha256');p.add_argument('--output',type=Path);p.add_argument('--report',type=Path)
    a=p.parse_args()
    if a.command=='verify-report':require(a.report is not None,'REPORT_PATH_REQUIRED');out=verify_report(a.report);code=0
    else:
        require(all((a.descriptor,a.subject,a.expected_descriptor_sha256,a.expected_manifest_sha256)),'EXPLICIT_BOUND_INPUT_REQUIRED')
        if a.command=='inspect-input':out=input_metadata(a.descriptor,a.subject,a.expected_descriptor_sha256,a.expected_manifest_sha256);code=0
        else:
            require(a.output is not None,'EXPLICIT_FRESH_OUTPUT_REQUIRED')
            out,code=execute(a.output,a.descriptor,a.subject,a.expected_descriptor_sha256,a.expected_manifest_sha256,a.expected_source_sha256)
    print(raw(out).decode(),end='',flush=True)
    if code:raise SystemExit(code)


if __name__=='__main__':main()
