"""One declared source-only live smoke; no Optimizer episode or quality retry."""
from pathlib import Path
from types import SimpleNamespace
import argparse,time
import pre_maker_runtime as rt
import pre_maker_intent as entry
import pre_maker_spec as sm
from global_k54.common import read,exact,save,digest,sha,now
from steerdec.user_intent import require,check_constraints

REQUEST='Use fewer than five services. Create a service named Audit. Keep T0001 and T0002 together, without pinning them to a particular service. Keep T0003 and T0004 in different services. T0005 must remain in Audit. T0006 must not be in Audit.'

def run(root):
    import optimizer_partition as p
    import user_intent_adapter as bridge
    root=Path(root).resolve();descriptor=root.parent/'intent_v11/saved/preparation/projection/input/veriarch-input.json'
    require(read(root/'qualification/focused/QUALIFICATION.json')['status']=='PASS','QUALIFICATION_REQUIRED','Focused CPU qualification must pass')
    auth=p.authenticate_source(descriptor);cat=sm.catalog(auth)
    require(len(cat['entities'])==25,'BINDING_ERROR','Declared PetClinic N=25')
    freeze=dict(version=entry.VERSION,request=REQUEST,project=cat['project'],catalog_id=cat['catalog_id'],
        handle_mapping=cat['entities'][:6],expected_domain=[3,4],max_fresh_translation=1,max_fresh_K=1,
        constructor_executions=1,optimizer_episodes=0,K_sweep=False,quality_retries=0,historical_partition_inputs=False)
    exact(root/'SMOKE_DECLARATION.json',freeze)
    def accept(cat,spec):
        require(len(spec['services'])==1 and spec['services'][0]['name']=='Audit','TRANSLATION_INVALID','Declared Audit service must be represented exactly')
        sid=spec['services'][0]['id'];axis=[e['id'] for e in cat['entities']]
        require(spec['k_clauses']==[dict(op='lt',value=5)] and spec['rules']==dict(pins={axis[4]:sid},
                together=[sorted(axis[:2])],separate=[sorted(axis[2:4])],allowed={},forbidden={axis[5]:[sid]}),
                'TRANSLATION_INVALID','Translation must represent exactly the fixed smoke request; no host repair')
        require(sm.choose_policy(axis,spec)['allowed_K']==[3,4],'CONSTRAINT_CONFLICT','Declared smoke domain')
    out=root/'smoke';args=SimpleNamespace(descriptor=descriptor,config=rt.STANDARD/'metadata/METHOD_CONFIG.json',
        out=out,source_root=None,provider_data=rt.STANDARD/'code',cache=root/'runtime_cache')
    begin=time.perf_counter();receipt=entry.execute(args,intent=REQUEST,accept_translation=accept)
    parent=entry.verify_receipt(out/'PRODUCTION_RECEIPT.json')
    if not (out/'native_start/PARTITION_START.json').exists():
        start=p.publish_start(parent,out/'native_start',digest('pre-maker-smoke-cold-only'))
        m,source,bundle,cold=bridge.prepare_native(start,out/'native_cold')
        exact(out/'COLD_CHECK.json',dict(cold=cold,budgets=m['budgets'],optimizer_started=False))
    cold=read(out/'COLD_CHECK.json')
    require(cold['cold']['zero_used'] and cold['cold']['whole_components'] and cold['cold']['component_count']==25,
            'BINDING_ERROR','Exact cold TYPE start')
    reloaded=p.validate(descriptor,out/'FINAL_PARTITION.json')['parent']
    require(all(reloaded[k]==parent[k] for k in ('assignment','catalog','rules','Q_exact','revision_id')),'BINDING_ERROR','Exact reload')
    mapping=read(out/'maker/K_PROFILE.json')['header']['user_restrictions']['constrained_TYPE_mapping']
    require({r['canonical_id'] for r in mapping}=={e['id'] for e in cat['entities'][:6]},'BINDING_ERROR','Every smoke rule entity appears in visible K mapping')
    # Only now compute inexpensive descriptive official columns, never feed them back.
    official=bridge.state_report(parent['assignment'],parent['catalog'],parent['rules'],parent['auth'],parent['Q_exact'])['official']
    responses=[]
    for path in sorted(out.rglob('RESPONSE.json')):
        r=read(path)
        if 'response' not in r:continue
        v=r['response'];responses.append(dict(path=path.relative_to(out).as_posix(),sha256=sha(path.read_bytes()),
            input_tokens=v.get('prompt_eval_count'),output_tokens=v.get('eval_count'),context=32768,
            output_reserve=2048 if 'translation' in path.parts or 'concern' in path.parts else 128,
            done_reason=v.get('done_reason'),wall_seconds=r.get('wall_seconds'),provider_total_duration_ns=v.get('total_duration')))
    result=dict(status='SUCCESS',version=entry.VERSION,N=25,selected_K=receipt['K'],K_origin=receipt['K_origin'],allowed_K=receipt['allowed_K'],
        rules_satisfied=not check_constraints(parent['assignment'],parent['rules']),exact_native_bind_export_reload=True,
        named_services=parent['catalog'],Q_exact=parent['Q_exact'],official_after_seal=official,
        model_calls=dict(translation=sum('translation' in r['path'] for r in responses),concern=sum('concern' in r['path'] for r in responses),
            K=sum(r['path'].startswith('maker/K/') for r in responses),optimizer=0),responses=responses,
        constructor_executions=receipt['constructor_executions'],unique_baselines=receipt['unique_baselines'],
        model_visible_K_mapping=mapping,quality_retries=0,money='unmeasured',total_seconds=time.perf_counter()-begin,completed_UTC=now())
    save(root/'LIVE_RESULT.json',result);print('ONE_PRE_MAKER_SMOKE_COMPLETE',result,flush=True)
    return result

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('root',type=Path);a=ap.parse_args();run(a.root)
