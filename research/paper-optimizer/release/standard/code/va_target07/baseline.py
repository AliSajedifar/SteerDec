"""Fresh Task07 requests and saved-only export/verification; no default changes."""
import argparse
import os
import sys
import time
import traceback
from pathlib import Path
from va.common import raw,read,sha,require
from va_struct_core import core,storage,runner,baseline_only
from . import CONDITION,policy,artifacts

SOURCE=Path(__file__).resolve().parents[1]
BUDGET=dict(primary_hierarchies=1,primary_cuts=10,consumer_binds=10,core_seconds=120,consumer_seconds=600,request_seconds=3600,
            enforcement='Core cooperative between merges; consumer subprocess timeout; request cooperative between stages')


def code_bindings():
    return {p.relative_to(SOURCE).as_posix():sha(p.read_bytes()) for p in sorted(SOURCE.rglob('*.py')) if '__pycache__' not in p.parts}


def event(root,**row):
    runner.journal(root,row)



def guard_consumers(descriptors, receipts, root):
    """Original consumer allowlist plus durable start/return instrumentation."""
    import subprocess
    runner.guard_consumers(descriptors, receipts)
    guarded=subprocess.run
    def observed(argv,*args,**kwargs):
        require(kwargs.get('timeout')==600,'FIXED_CONSUMER_TIMEOUT')
        event(root,kind='CONSUMER_PROCESS_START',command=argv,outcome='UNKNOWN_UNTIL_RETURN')
        try:
            result=guarded(argv,*args,**kwargs)
            event(root,kind='CONSUMER_PROCESS_RETURN',command=argv,returncode=result.returncode)
            return result
        except BaseException as exc:
            event(root,kind='CONSUMER_PROCESS_EXCEPTION',command=argv,error_type=type(exc).__name__,message=str(exc))
            raise
    subprocess.run=observed


def copy_new(path,body):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
    require(path.read_bytes()==body,'COPY_READBACK')


def execute(root,binding,subject,profile,occurrence,source_root=None):
    scoring_start=policy.COUNTS['pure_modularity_evaluations']
    start=time.monotonic();root=Path(root).absolute();require(not root.exists(),'FRESH_ROOT_REQUIRED_NO_RETRY');state=dict(occurrence_id=occurrence,profile=profile,subject=subject,
        outcome='INCOMPLETE',phase='PREFLIGHT',ready=False,delivered=False,reported=False,errors=[],stages={},
        activity=dict(input_load_entries=0,input_load_returns=0,hierarchy_entries=0,hierarchy_returns=0,seal_entries=0,seal_returns=0,optional_evaluator_calls=0,model=0,R2=0),
        consumer_process_attempts=[],optional_work={k:'NOT_SCHEDULED' for k in baseline_only.OPTIONAL},budget=BUDGET)
    def stage(name,fn):
        require(time.monotonic()-start<=BUDGET['request_seconds'],'COOPERATIVE_REQUEST_DEADLINE')
        state['phase']=name;row=state['stages'].setdefault(name,dict(charged=0,entered=0,returned=0,completed=0,wall_seconds=0))
        row['charged']+=1;ordinal=row['charged'];event(root,kind='STAGE_START',stage=name,ordinal=ordinal,entry=None,outcome='UNKNOWN_UNTIL_FINISH')
        row['entered']+=1;t=time.monotonic()
        try:
            value=fn();row['returned']+=1;row['completed']+=1
            event(root,kind='STAGE_FINISH',stage=name,ordinal=ordinal,status='PASS');return value
        except BaseException as exc:
            event(root,kind='STAGE_EXCEPTION',stage=name,ordinal=ordinal,error_type=type(exc).__name__,message=str(exc));raise
        finally:row['wall_seconds']+=time.monotonic()-t
    try:
        expected=binding['inputs'][subject];desc=Path(expected['descriptor'])
        baseline_only.safe_output(root,desc);require(not root.exists(),'FRESH_ROOT_REQUIRED_NO_RETRY');root.mkdir()
        require(profile in policy.PROFILES and source_root is None,'TARGET_FRESH_ONLY')
        require(code_bindings()==binding['code_bindings'],'FROZEN_SOURCE_CLOSURE')
        require(sha(Path(sys.executable).read_bytes())==binding['interpreter']['sha256'] and sys.version==binding['interpreter']['version'],'FROZEN_INTERPRETER')
        meta=stage('INPUT_METADATA',lambda:baseline_only.input_metadata(desc,subject,expected['descriptor_sha256'],expected['manifest_sha256']))
        require(meta==expected,'FROZEN_INPUT_METADATA')
        stage('STORAGE_PREFLIGHT',lambda:baseline_only.storage_probe(root/'preflight'))
        stage('PROCESS_GUARD',lambda:guard_consumers([desc],state['consumer_process_attempts'],root))
        if source_root is None:
            def load():
                state['activity']['input_load_entries']+=1;data=storage.load(desc);state['activity']['input_load_returns']+=1;return data
            data=stage('INPUT_LOAD',load);support=stage('GRAPH_SUPPORT',lambda:baseline_only.graph_support(data))
            graph=policy.projection(data)
            require(sha(raw(graph))==binding['graph_inputs'][subject],'FROZEN_D_EVAL_GRAPH')
            storage.publish(root/'GRAPH_INPUT.json',graph)
            storage.publish(root/'WEIGHTED_GRAPH.json',policy.graph_receipt(graph['nodes'],graph['pairs']))
            storage.publish(root/'EVALUATION_INPUT.json',data['ev'])
            storage.publish(root/'WITNESSES.json',data['witnesses'])
            storage.publish(root/'DATA_CONTEXT.json',{k:data[k] for k in ('descriptor','descriptor_record','configuration','e','nodes','typed_audit')})
            def build():
                state['activity']['hierarchy_entries']+=1
                bank=policy.build(data['nodes'],data['pairs'],data['typed'],meta['cap'],timeout_seconds=BUDGET['core_seconds'])
                state['activity']['hierarchy_returns']+=1
                storage.publish(root/'RAW_BANK.json',bank)
                event(root,kind='RAW_BANK_PUBLISHED',sha256=sha(raw(bank)));return bank
            bank=stage('PRIMARY_BUILD',build);sealed_K=list(core.KS);origin=None
        view=stage('DERIVE_POLICY',lambda:policy.derive(bank,graph,profile))
        for cut in view['cuts']:storage.host_validate(data,cut)
        if sealed_K is None:sealed_K=[view['selected']['K']]
        storage.publish(root/'SELECTION.json',view['selection'])
        if view['amendment']:storage.publish(root/'AMENDMENT.json',view['amendment'])
        method=dict(condition=CONDITION,execution_profile='BASELINE_ONLY_TARGET07_V1',profile=profile,subject=subject,occurrence_id=occurrence,
            input=meta,code_bindings=binding['code_bindings'],binding_sha256=sha(raw(binding)),budget=BUDGET,output=str(root),
            interpreter=sys.executable,runtime_root=str(SOURCE/'consumer_runtime'),graph_support=support,raw_bank_sha256=sha(raw(bank)),
            weighted_graph_sha256=sha((root/'WEIGHTED_GRAPH.json').read_bytes()),
            graph_input_sha256=sha(raw(graph)),placement_policy=view['placement'],selection_policy=view['selection_policy'],
            selection_sha256=sha(raw(view['selection'])),selected_K=view['selected']['K'],effective_cuts_sha256=sha(raw(view['cuts'])),
            sealed_K=sealed_K,ablation_source=origin,automatic_promotion=False)
        storage.publish(root/'METHOD.json',method)
        copy_new(root/'descriptor.json',desc.read_bytes());copy_new(root/'input-manifest.json',(desc.parent/'manifest.json').read_bytes())
        copy_new(root/'components.json',(desc.parent/read(desc)['roles']['components']).read_bytes())
        event(root,kind='METHOD_FROZEN_BEFORE_SEALS',sha256=sha(raw(method)))
        for k in sealed_K:
            cut=next(c for c in view['cuts'] if c['K']==k)
            def seal(cut=cut):
                state['activity']['seal_entries']+=1;r=artifacts.seal(data,cut,root/'candidates'/f'K{cut["K"]:02d}',method)
                state['activity']['seal_returns']+=1;return r
            stage('SEAL',seal)
        ready=stage('READINESS',lambda:artifacts.publish_ready(root));state['ready']=True;state['selected']=ready['selected']
        state['delivery']=stage('BASELINE_EXPORT',lambda:artifacts.export(root));state['delivered']=True
        state['outcome']='BASELINE_DELIVERED_REPORT_PENDING'
    except BaseException as exc:
        state['outcome']='FAILED';state['errors'].append(dict(phase=state['phase'],type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()));traceback.print_exc()
        if root.is_dir() and (root/'selected/BASELINE_READY.json').is_file():
            try:
                ready=artifacts.authenticate(artifacts.source_files(root),True);state['ready']=True;state['selected']=ready['selected']
            except BaseException as secondary:state['errors'].append(dict(phase='SAVED_READINESS_CHECK',message=str(secondary),traceback=traceback.format_exc()))
    state['wall_before_report']=time.monotonic()-start
    state['activity']['policy_and_saved_validation_modularity_evaluations']=policy.COUNTS['pure_modularity_evaluations']-scoring_start
    state['activity']['core_cut_modularity_evaluations']=10*state['activity']['hierarchy_returns'] if state['activity']['hierarchy_entries']==state['activity']['hierarchy_returns'] else None
    try:
        require(root.is_dir(),'NO_SAFE_OUTPUT_FOR_REPORT')
        storage.publish(root/'OPERATION.json',state)
        files={'STATUS.json':raw(state)}
        if (root/'EVENTS.jsonl').is_file():files['EVENTS.jsonl']=(root/'EVENTS.jsonl').read_bytes()
        state['report']=artifacts.write_zip(root/'delivery/report for chatgpt.zip',files)
        storage.publish(root/'delivery/REPORT_VERIFIED.json',state['report']);state['reported']=True
        if state['ready'] and state['delivered'] and not state['errors']:state['outcome']='COMPLETE'
    except BaseException as exc:
        state['errors'].append(dict(phase='COMPACT_REPORT',message=str(exc),traceback=traceback.format_exc()));traceback.print_exc()
    state['wall_total']=time.monotonic()-start
    if root.is_dir() and not (root/'FINAL.json').exists():storage.publish(root/'FINAL.json',state)
    return state,0 if state['outcome']=='COMPLETE' else 1


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('run','export','verify'))
    p.add_argument('--binding',type=Path);p.add_argument('--expected-binding-sha256');p.add_argument('--subject');p.add_argument('--profile',choices=policy.PROFILES)
    p.add_argument('--output',type=Path);p.add_argument('--occurrence');p.add_argument('--from-root',type=Path);p.add_argument('--capsule',type=Path);p.add_argument('--expected-sha256')
    args=p.parse_args()
    if args.command=='verify':result=artifacts.verify_capsule(args.capsule,args.expected_sha256);code=0
    elif args.command=='export':
        artifacts.authenticate(artifacts.source_files(args.from_root),True)
        files=artifacts.source_files(args.from_root,False);files['BASELINE_READY.json']=(args.from_root/'selected/BASELINE_READY.json').read_bytes()
        result=artifacts.write_zip(args.output,files);artifacts.verify_capsule(args.output,result['sha256']);code=0
    else:
        require(all((args.binding,args.expected_binding_sha256,args.subject,args.profile,args.output,args.occurrence)),'EXPLICIT_BOUND_REQUEST_REQUIRED')
        require(sha(args.binding.read_bytes())==args.expected_binding_sha256,'EXPECTED_EXECUTION_BINDING')
        result,code=execute(args.output,read(args.binding),args.subject,args.profile,args.occurrence,None)
    print(raw(result).decode(),end='',flush=True)
    if code:raise SystemExit(code)

if __name__=='__main__':main()
