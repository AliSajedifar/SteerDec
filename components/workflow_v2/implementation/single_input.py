"""Public fresh raw-checkout -> retained Maker -> retained native optimizer CLI."""
import argparse, json, os, subprocess, sys, time, traceback
from pathlib import Path
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[name]='1'
from global_k54.common import read, raw, sha, digest, exact, save, require, now
from wrapper_phases import PhaseClock, saved_phases
from single_adapter import VERSION, prepare, adapter_scope, checked_load

def command(args,path):
    args=list(map(str,args));started=now();tick=time.perf_counter()
    with path.with_suffix('.log').open('w') as log:
        from release_view import HERE
        done = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, text=True,
                              env=dict(os.environ, PYTHONPATH=str(HERE), PYTHONDONTWRITEBYTECODE='1'))
    result=dict(args=args,started_UTC=started,ended_UTC=now(),seconds=time.perf_counter()-tick,returncode=done.returncode,log=str(path.with_suffix('.log')))
    exact(path,result);require(done.returncode==0,'CHILD_STAGE_FAILED:'+str(path));return result

class ObservedClient:
    def __init__(self,client,path):self.client=client;self.path=path
    def __getattr__(self,n):return getattr(self.client,n)
    def complete(self,request,logical_id,*args,**kwargs):
        tick=time.perf_counter();result=None;error=None
        record=dict(logical_id=logical_id,started_UTC=now(),request_sha256=digest(request.payload),options=request.payload.get('options'),
          capacity=request.accounting.measure(request.payload)[0])
        try:result=self.client.complete(request,logical_id,*args,**kwargs);return result
        except BaseException as exc:error=type(exc).__name__+': '+str(exc);raise
        finally:
            record.update(ended_UTC=now(),model_wall_seconds=time.perf_counter()-tick,returned=result is not None,error=error,usage=None if result is None else result.details.get('usage'))
            with self.path.open('ab') as f:f.write(raw(record));f.flush();os.fsync(f.fileno())
            print('SINGLE_OPTIMIZER_CALL',logical_id,record['model_wall_seconds'],record['returned'],flush=True)

def execute(a):
    from workflow_operations import operation_lock
    with operation_lock(a.out):
        return _execute_locked(a)


def _execute_locked(a):
    out=a.out.resolve();require(not out.exists(),'CREATE_ONCE_COMPOSITE_NO_QUALITY_RETRY')
    from release_view import composite_releases
    native = Path(__file__).resolve().parents[1]
    maker, profile = composite_releases(native, a.release, a.maker_release, a.intake)
    from workflow_calibration import load
    from raw_source import preparation
    maker_calibration = load(a.provider_data, maker)
    native_calibration = load(native/'code', native)
    root = a.source_root.resolve()
    commit = subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()
    require(commit == a.expected_commit, 'DECLARED_CHECKOUT_COMMIT')
    tree = subprocess.check_output(['git','-C',str(root),'rev-parse',commit+'^{tree}'],text=True).strip()
    gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],text=True).splitlines()
    require(gpu==['NVIDIA L4'],'EXACTLY_ONE_L4_NO_SUBSTITUTE')
    out.mkdir(parents=True);clock=PhaseClock(out);tick=time.perf_counter();stage='admission'
    plan=dict(version=VERSION,mode='FRESH_RAW_COMPOSITE',run_id=a.run_id,created_UTC=now(),output_namespace=str(out),
      declared_checkout=str(root), expected_commit=commit, expected_tree=tree, repository_key=a.repository_key,
      roots=[dict(path=name, role='PRODUCTION') for name in a.production_root],
      exclusions=a.exclude, build_descriptor=a.build_descriptor,
      maker_calibration=maker_calibration.binding, native_calibration=native_calibration.binding,
      source_fallback_v2='OFF',experimental_repair='OFF',P5_B_C='RETAINED',P5_A='INACTIVE',
      limits=dict(baselines=1,optimizer_arms=1,starts=45,scans=45,rounds=15,commits=15,movements=15,focus_types=6,native_excluded_sets=10,candidate_rows='max(220,41*(K-1))'),
      native_profile=profile,release=str(native),release_manifest_sha256=sha((native/'metadata/RELEASE_IDENTITIES.json').read_bytes()),
      maker_release=str(maker),maker_manifest_sha256=sha((maker/'metadata/RELEASE_IDENTITIES.json').read_bytes()),
      bridge_files={p.name:sha(p.read_bytes()) for p in sorted(Path(__file__).parent.glob('*.py'))},
      intake_entrypoint=str(a.intake.resolve()),intake_sha256=sha(a.intake.read_bytes()),gpu=gpu,
      historical_scientific_inputs=False,endpoint_rule='LAST_CONFIRMED_NO_METRIC_SELECTION')
    from va.request_contract import REVISION as REQUEST_REVISION,EXPERIMENTS
    plan.update(request_contract=REQUEST_REVISION,optimizer_experiments=EXPERIMENTS)
    exact(out/'RUN_PLAN.json',plan)
    selection = ['--composite-plan', out/'RUN_PLAN.json', '--plan-sha256', sha((out/'RUN_PLAN.json').read_bytes())]
    maker_calls = None
    work = None
    endpoint_complete = False
    report_complete = False
    try:
        commit=subprocess.check_output(['git','-C',str(a.source_root),'rev-parse','HEAD'],text=True).strip()
        require(commit==a.expected_commit,'DECLARED_CHECKOUT_COMMIT')
        require(not subprocess.check_output(['git','-C',str(a.source_root),'status','--porcelain'],text=True).strip(),'CLEAN_CHECKOUT')
        stage='parser_preparation'
        with clock.segment('preparation',stage=stage):
            cmd=[sys.executable,'-B',a.intake,'prepare','--assets',a.assets,'--out',out/'preparation','--source-root',a.source_root,
              '--repository-key',a.repository_key,'--build-descriptor',a.build_descriptor,'--java-home',a.java_home,'--maven-home',a.maven_home,'--maven-archive',a.maven_archive]
            for value in a.production_root:cmd+=['--production-root',value]
            for value in a.exclude:cmd+=['--exclude',value]
            command(cmd + selection,out/'PREPARE_COMMAND.json')
            prepared=read(out/'preparation/INTEGRATION_STATUS.json');require(prepared['status']=='PREPARED','FRESH_PREPARATION_COMPLETE')
            descriptor=Path(prepared['descriptor']);require(descriptor.resolve().is_relative_to(out/'preparation'),'FRESH_DESCRIPTOR_FROM_THIS_INVOCATION')
            accepted = preparation(out, plan, descriptor)
            exact(out/'ACCEPTED_INPUT.json', accepted)
            accepted_sha = sha((out/'ACCEPTED_INPUT.json').read_bytes())
        stage='baseline_maker'
        with clock.segment('scientific_arm',stage=stage):
            command([sys.executable,'-B',a.intake,'baseline','--release',maker,'--assets',a.assets,'--out',out/'baseline_integration',
              '--prepared-descriptor',descriptor,'--baseline-out',out/'baselines','--provider-data',a.provider_data,'--cache',a.cache,
              '--accepted-sha256', accepted_sha, *selection],out/'MAKER_COMMAND.json')
            completion=read(out/'baseline_integration/INTEGRATION_STATUS.json')
            require(completion['status']=='BASELINE_SEALED_SUCCESS' and
                    completion['completion']['maker_manifest_sha256']==plan['maker_manifest_sha256'] and
                    completion['accepted_input'] == accepted and
                    sha((out/'ACCEPTED_INPUT.json').read_bytes()) == accepted_sha,
                    'CURRENT_INTAKE_COMPLETION')
            maker_calls = completion['new_model_calls']
        stage='native_bind'
        with clock.segment('preparation',stage=stage):
            m,source,auth,receipt=prepare(descriptor,out/'baselines/current_monolith','current_monolith',out/'optimizer',native,out/'RUN_PLAN.json',out/'baseline_integration/INTEGRATION_STATUS.json')
        if receipt['status'] == 'NATIVE_NOT_APPLICABLE':
            from workflow_usage import invocation
            work = invocation('BASELINE_ONLY', maker=maker_calls)
            status = dict(status=receipt['status'], stage=stage, mode=plan['mode'], completed_UTC=now(),
                          baseline_sealed=True, optimizer_started=False, scientific_endpoint_complete=False,
                          scientifically_closed=False, report_complete=False, delivery_complete=False,
                          applicability=receipt, phase_clocks=saved_phases(out), invocation=work,
                          new_model_calls=work['physical_starts'])
            exact(out/'COMPOSITE_STATUS.json', status)
            stage='delivery'
            print(json.dumps(status), flush=True)
            from workflow_applicability import native_exit_code
            return native_exit_code(status)
        stage='optimizer';resources=None
        from r2_pair.cli import provider
        from r2_pair.runner import run_pair
        from r2_pair.native_export import read_endpoint
        from va.evidence import assemble
        from va.budgeted_history import VIEW
        from va.channel import bind,reset,NativeGate,focus_language
        evidence=assemble(descriptor,view=VIEW);token=bind(evidence,request_contract=m['run_spec']['request_contract'])
        def close():
            nonlocal resources
            if resources is not None:
                old=resources;resources=None
                with clock.segment('cleanup',stage='optimizer_provider'):old[3]()
        def provider_factory():
            nonlocal resources
            require(m['run_spec']['dispatch_authorized'],'LIVE_AUTHORITY_REQUIRED')
            with clock.segment('provider_setup',stage='optimizer'):
                setup=out/'optimizer/provider';setup.mkdir()
                resources=provider(a.cache,setup,calibration=native_calibration)
                client,accounting,native,_=resources[:4]
                exact(out/'optimizer/PROVIDER_IDENTITY.json',dict(tokenizer=accounting.identity,calibration=accounting.workflow_binding,runtime=read(setup/'infrastructure.json'),empty_loads=1,warmup_generations=0))
            gate=NativeGate(focus_language().NativeGate(native.converter,native.vocabulary,out/'optimizer/native-focus'))
            return ObservedClient(client,out/'optimizer/MODEL_CALLS.jsonl'),accounting,gate,close
        try:
            with clock.segment('scientific_arm',stage='optimizer'),adapter_scope():
                result=run_pair(m,out/'optimizer/r2',source=source,arm_loader=checked_load,provider_factory=provider_factory,export_mode='compact-v1')
            exact(out/'optimizer/R2_RESULT.json',result)
        finally:
            reset(token);close()
        stage='endpoint_seal'
        endpoint,verification=read_endpoint(result,evidence_root=out/'optimizer/r2')
        seal=dict(sealed_UTC=now(),endpoint=endpoint,verification=verification,result_sha256=digest(result),official_evaluation=False)
        exact(out/'optimizer/ENDPOINT_SEAL.json',seal)
        require(result['status']=='COMPLETE' and endpoint is not None and result['arms'][0]['scientifically_closed'],'OPTIMIZER_NOT_COMPLETE')
        require(result['arms'][0]['starts']>0,'NATIVE_BIND_IS_NOT_OPTIMIZER_EXECUTION')
        endpoint_complete = True
        stage='official_report'
        with clock.segment('report_packaging',stage=stage):
            from single_report import report_fixed, usage
            cost = usage(out, auth, result, Path(result['review']['path']))
            work = cost['invocation']
            report_fixed(out,auth,receipt,result,seal,cost)
        report_complete = True
        stage='status_publication'
        status = dict(status='COMPLETE', mode=plan['mode'], one_public_invocation=True,
                      invocation=work, new_model_calls=work['physical_starts'], baseline_sealed=True,
                      scientific_endpoint_complete=True, scientifically_closed=True,
                      report_complete=True, delivery_complete=False, completed_UTC=now(),
                      wall_seconds=time.perf_counter()-tick, source_fallback_v2='OFF',
                      experimental_repair='OFF', phase_clocks=saved_phases(out))
        exact(out/'COMPOSITE_STATUS.json', status)
        stage='delivery'
        print(json.dumps(status), flush=True)
    except BaseException as exc:
        # A failed report never revokes a confirmed endpoint. Do not infer a
        # physical call count from the presence of a model log or seal.
        if stage == 'native_bind' and maker_calls is not None:
            from workflow_usage import invocation
            work = invocation('BASELINE_ONLY', maker=maker_calls)
        failure = dict(status='FAILED', stage=stage, mode=plan['mode'], completed_UTC=now(),
                       wall_seconds=time.perf_counter()-tick, invocation=work,
                       new_model_calls=work['physical_starts'] if work is not None else None,
                       baseline_seal_retained=(out/'baselines/current_monolith/FINAL_SEAL.json').is_file(),
                       endpoint_seal_retained=(out/'optimizer/ENDPOINT_SEAL.json').is_file(),
                       scientific_endpoint_complete=endpoint_complete, scientifically_closed=endpoint_complete,
                       report_complete=report_complete, delivery_complete=False,
                       error=type(exc).__name__+': '+str(exc), traceback=traceback.format_exc(),
                       quality_retry=False, phase_clocks=None)
        try:
            failure['phase_clocks'] = saved_phases(out)
        except (OSError, ValueError, TypeError, AttributeError) as observation:
            failure['phase_error'] = type(observation).__name__ + ': ' + str(observation)
        if endpoint_complete:
            failure.update(endpoint_seal=str(out/'optimizer/ENDPOINT_SEAL.json'),
                           closure=result['arms'][0]['closure'], known_maker_calls=maker_calls,
                           recovery=['report', 'ordinary-report', '--composite', str(out), '--producer',
                                     'small_n' if profile == 'workflow_small_n' else 'production', '--out', 'NEW_REPORT.json'])
        destination = out/'COMPOSITE_STATUS.json'
        if destination.exists():
            destination = out/'COMPOSITE_FAILURE.json'
        exact(destination, failure)
        if endpoint_complete and stage != 'delivery':
            try:
                print(json.dumps(failure, sort_keys=True), flush=True)
            except (OSError, ValueError):
                pass  # The failure is durable. Preserve its original exception.
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__, allow_abbrev=False);p.add_argument('mode',choices=['run'])
    for name in ('assets','release','intake','out','source-root','java-home','maven-home','maven-archive','provider-data','cache'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--maker-release',type=Path,help='Ordinary Maker release. Defaults to CURRENT_RELEASE.json.')
    for name in ('run-id','repository-key','expected-commit'):p.add_argument('--'+name,required=True)
    p.add_argument('--production-root',action='append',required=True);p.add_argument('--exclude',action='append',default=[]);p.add_argument('--build-descriptor',default='pom.xml')
    raise SystemExit(execute(p.parse_args()))
if __name__=='__main__':main()
