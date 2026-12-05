"""Exactly one saved-baseline native optimizer invocation; no Maker or source parser."""
from pathlib import Path
from copy import deepcopy
import os,json,time,sys,subprocess,traceback
from global_k54.common import read,save,exact,sha,digest,now,require
from single_adapter import VERSION,authenticate,prepare,adapter_scope,checked_load
from va.request_contract import REVISION,EXPERIMENTS

def prepare_saved(root):
    root=Path(root);release=root/'release';saved=root/'saved/fresh';out=root/'smoke'
    require(not out.exists(),'ONE_SMOKE_NAMESPACE_NO_RETRY');out.mkdir()
    descriptor=saved/'preparation/projection/input/veriarch-input.json';base=saved/'baselines/current_monolith'
    auth=authenticate(descriptor,base,'current_monolith')
    plan=dict(version=VERSION,mode='SAVED_BASELINE_OPTIMIZER_SMOKE',run_id='REQUEST_CONTRACT_PETCLINIC_20261102',created_UTC=now(),
        source_fallback_v2='OFF',experimental_repair='OFF',request_contract=REVISION,optimizer_experiments=EXPERIMENTS,
        release=str(release),release_manifest_sha256=sha((release/'metadata/RELEASE_IDENTITIES.json').read_bytes()),
        bridge_files={p.name:sha(p.read_bytes()) for p in sorted(Path(__file__).parent.glob('*.py'))},
        saved_descriptor_sha256=sha(descriptor.read_bytes()),saved_seal_sha256=digest(auth['seal']),
        acceptance='Mechanical request/admission/binding/recovery checks and one native execution pass, independent of endpoint quality.',
        placement_quality_effect='UNESTABLISHED',maximum_arms=1,quality_retry=False,Maker_runs=0,source_parser_runs=0)
    exact(out/'RUN_PLAN.json',plan)
    m,source,auth,binding=prepare(descriptor,base,'current_monolith',out/'optimizer',release,out/'RUN_PLAN.json')
    require(binding['N']==25 and binding['K']==5 and binding['initial_Q']=='2582702/1019337','AUTHORIZED_BASELINE_Q')
    exact(out/'PREPARED.json',dict(source=str(source),manifest=m,binding=binding))
    return m,source,auth,binding

def run(root):
    root=Path(root);out=root/'smoke';tick=time.perf_counter()
    require(read(root/'qualification/QUALIFICATION.json')['status']=='PASS','PRELIVE_QUALIFICATION_REQUIRED')
    require(not (out/'LIVE_INTENT.json').exists(),'ONE_FRESH_ARM_NO_REDISPATCH')
    require(subprocess.check_output(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],text=True).splitlines()==['NVIDIA L4'],'OWNED_L4_REQUIRED')
    prepared=read(out/'PREPARED.json');m=prepared['manifest'];source=Path(prepared['source']);binding=prepared['binding']
    reg=read(source/'pair_data/SINGLE_REGISTRATION.json');auth=authenticate(reg['descriptor'],reg['baseline'],reg['baseline_run_id'])
    exact(out/'LIVE_INTENT.json',dict(created_UTC=now(),request_contract=REVISION,one_arm=True,prelive_checks_sha256=sha((root/'qualification/QUALIFICATION.json').read_bytes())))
    from r2_pair.cli import provider
    from r2_pair.runner import run_pair
    from r2_pair.native_export import read_endpoint
    from va.evidence import assemble
    from va.budgeted_history import VIEW
    from va.channel import bind,reset,NativeGate,focus_language
    from single_input import ObservedClient
    resources=None;token=bind(assemble(auth['descriptor'],view=VIEW),request_contract=m['run_spec']['request_contract'])
    def close():
        nonlocal resources
        if resources is not None:
            old=resources;resources=None;old[3]()
    def provider_factory():
        nonlocal resources
        folder=out/'optimizer/provider';folder.mkdir()
        resources=provider(root/'runtime_cache',folder);client,accounting,native,_=resources[:4]
        exact(out/'optimizer/PROVIDER_IDENTITY.json',dict(tokenizer=accounting.identity,runtime=read(folder/'infrastructure.json'),empty_loads=1,warmup_generations=0))
        return ObservedClient(client,out/'optimizer/MODEL_CALLS.jsonl'),accounting,NativeGate(focus_language().NativeGate(native.converter,native.vocabulary,out/'optimizer/native-focus')),close
    try:
        with adapter_scope():result=run_pair(m,out/'optimizer/r2',source=source,arm_loader=checked_load,provider_factory=provider_factory,export_mode='compact-v1')
        exact(out/'optimizer/R2_RESULT.json',result)
        endpoint,verification=read_endpoint(result,evidence_root=out/'optimizer/r2')
        seal=dict(sealed_UTC=now(),endpoint=endpoint,verification=verification,result_sha256=digest(result),official_evaluation=False)
        exact(out/'optimizer/ENDPOINT_SEAL.json',seal)
        require(result['status']=='COMPLETE' and endpoint is not None and result['arms'][0]['scientifically_closed'] and result['arms'][0]['starts']>0,'NATIVE_EXECUTION_INCOMPLETE')
        from global_k54.official import measure
        from fractions import Fraction
        b,h=auth['b'],auth['h'];services=h['configuration']['service_ids'];owners={r['entity_id']:r['service_id'] for r in endpoint['state']['assignments']}
        final=[services.index(owners[t]) for t in b['type_order']]
        exact(out/'OFFICIAL_INTENT.json',dict(endpoint_seal_sha256=digest(seal),created_UTC=now(),selection_dependency=False))
        initial=measure(auth['f'],b['canonical_assignment']);last=measure(auth['f'],final)
        metrics=('SM','Static_ICP','IFN','NED_5_20','NED_R')
        delta={k:dict(raw=last[k]-initial[k],percentage_points=(last[k]-initial[k])*100 if k in ('Static_ICP','NED_5_20','NED_R') else None,
            relative_percent=None if initial[k]==0 else (last[k]-initial[k])/initial[k]*100) for k in metrics}
        calls=[json.loads(x) for x in (out/'optimizer/MODEL_CALLS.jsonl').read_text().splitlines()]
        cost=dict(calls=len(calls),input_tokens=sum(x['usage']['prompt_eval_count'] for x in calls),output_tokens=sum(x['usage']['eval_count'] for x in calls),
            cached_input_tokens=sum(x['usage'].get('prompt_eval_cached_count',0) for x in calls),peak_context_input_tokens=max(x['capacity']['input_tokens'] for x in calls),
            model_wall_seconds=sum(x['model_wall_seconds'] for x in calls),arm_wall_seconds=time.perf_counter()-tick,empty_loads=1,warmup_generations=0,monetary_cost=None,compute_units=None)
        q0=Fraction(binding['initial_Q']);q1=Fraction(endpoint['Q']['exact'])
        data=dict(status='COMPLETE',mode='SAVED_BASELINE_OPTIMIZER_SMOKE',N=b['N'],K=b['chosen_K'],baseline_sizes=b['sizes_in_service_order'],
            baseline_ownership=h['assignment'],endpoint_ownership=endpoint['state']['assignments'],source_binding=auth['d']['scientific_binding'],
            initial_official=initial,endpoint_official=last,signed_endpoint_minus_baseline=delta,Q=dict(initial=str(q0),endpoint=str(q1),delta=str(q1-q0)),
            native=result['arms'][0],cost=cost,calls=calls,endpoint_seal=seal,request_contract=REVISION,optimizer_experiments=EXPERIMENTS,
            placement_quality_effect='UNESTABLISHED',historical_reference_is_control=False,Maker_runs=0,source_parser_runs=0)
        exact(out/'PILOT_RESULTS.json',data);print('ONE_NATIVE_SMOKE_COMPLETE',json.dumps(dict(Q=data['Q'],native=data['native'],cost=cost)),flush=True)
    except BaseException as exc:
        save(out/'INCOMPLETE.json',dict(status='INCOMPLETE',error=repr(exc),traceback=traceback.format_exc(),elapsed_seconds=time.perf_counter()-tick,no_quality_retry=True));raise
    finally:reset(token);close()

if __name__=='__main__':run(Path(sys.argv[1]))
