"""Matched-pair binding over successful SEM bootstrap; seal before inherited metrics."""
from pathlib import Path
import zipfile, sys
from experiments.semantic_feasible_hybrid.contract import raw,decode,sha,identity,require,index
from experiments.semantic_feasible_hybrid.profile import ROOT,PROFILE
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter
from . import composition_requests as q
from .driver import plan_or_resume
from .export import export


def load_pair(path):
    with zipfile.ZipFile(path) as z:
        manifest=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(manifest['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for name,entry in manifest['files'].items():
            body=z.read(name);require(entry==dict(bytes=len(body),sha256=sha(body)),'PAIR_MEMBER_HASH:'+name)
        meta=decode(z.read('bundle.json'));capacity=decode(z.read('CAPACITY.json'))
        require(meta['experiment']=='comp-2718' and meta['default_enabled'] is True,'HYB_SEM_IDENTITY')
        binding=meta['source_binding'];require(binding['identity']==identity(binding['files']),'SOURCE_BINDING')
        require(capacity['status']=='PASS' and capacity['source_identity']==binding['identity'],'OFFLINE_CAPACITY_BINDING')
        for name,h in binding['files'].items():require(sha((ROOT/name).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+name)
        for name,module in list(sys.modules.items()):
            if name in ('steerdec','experiments') or name.startswith(('steerdec.','experiments.')):
                origin=getattr(module,'__file__',None)
                if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+name)
        rows=q.inputs();plans=q.plans()
        prepared={n:z.read('ORIGINALS/'+n+'.prepared.json') for n in q.ORDER}
    require(set(rows)==set(plans)==set(q.ORDER),'EXACT_PROJECTS')
    from experiments.count_first.contract import validate_plan
    for name,p in plans.items():
        r=rows[name];validate_plan(p)
        require(identity(p)==r['plan_identity'] and p['joint_evidence']['view']['edges']==r['edges'],'ORIGINAL_PLAN_VIEW_BINDING')
        require(index(p)['aliases']==r['alias_map'],'ORIGINAL_ALIAS_BINDING')
        require(sha(prepared[name])==p['prepared_sha256']==r['prepared_sha256'],'ORIGINAL_PREPARED')
        original=decode(prepared[name])['snapshot']['input']['original']
        require(original['context']['configuration']==p['configuration'],'ORIGINAL_CONFIGURATION')
        guard=original['contract']
        require(guard['guard_policy']=='absolute_state_entity_occupancy_only' and guard['guard_min_lexical_s'] is None,'ORIGINAL_GUARD')
        require((guard['guard_min_service_size'],guard['guard_max_service_size'])==(p['occupancy']['min'],p['occupancy']['max']),'ORIGINAL_OCCUPANCY')
    require({n:r['batches'] for n,r in rows.items()}==capacity['batches'],'FROZEN_BATCH_BINDING')
    require({n:r['identity'] for n,r in rows.items()}==capacity['projection_identities'],'PROJECTION_BINDING')
    frozen=q.frozen_cases();require(set(frozen)==set(q.ORDER),'FROZEN_PROJECTS')
    receipts={n:q.verify_frozen(frozen[n],plans[n],rows[n],prepared[n]) for n in q.ORDER}
    require({n:r['payload_identity'] for n,r in frozen.items()}==meta['frozen_payload_identities'],'FROZEN_MANIFEST_BINDING')
    require({n:r['context_sha256'] for n,r in receipts.items()}==capacity['context_hashes'],'MEASURED_CONTEXT_BINDING')
    study=dict(study_id='comp-2718',method='BOUNDED-ROSTER-COMPOSITION',project_order=q.ORDER,projects=plans,inputs=rows,
        frozen=frozen,frozen_receipts=receipts,profile=PROFILE,optimizer_authorized=False,independent_semantic_review='NOT_RUN')
    return study,prepared,meta


def execute(study,prepared,root,output,resources,bindings,*,scripted=False):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);state=None;observations=None;failure=None
    if scripted:require(all(n.startswith('Synthetic') for n in study['project_order']),'SCRIPTED_SYNTHETIC_ONLY')
    # Import/probe paths change on a same-pair Colab reopen. Only immutable science
    # identities belong in the execution claim; diagnostics retain their own receipt.
    claim=identity(dict(study=study,source_identity=bindings['source_identity'],
                        input_sha256=bindings.get('input_sha256'),scripted=scripted))
    try:
        path=root/'execution.jsonl'
        with writer_lock(path):
            recovered,flow=read(path) if path.exists() else (None,None)
            if flow:require(flow['claim']==claim,'EXECUTION_CLAIM')
            with JournalWriter(path,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=claim,planning=None,postseal=None,closed=False)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(study,prepared,dict(enabled=True,optimizer_authorized=False,scripted=scripted),
                        root/'planning',resources=resources,source_identity=bindings['source_identity'])
                    flow['planning']=put(root,state);save()
                state=get(root,flow['planning']);require(state['sealed'],'GLOBAL_SEAL_REQUIRED')
                if not flow['postseal']:
                    if scripted:
                        observations=dict(status='NOT_RUN_SCRIPTED_FIXTURE',rows=[],real_project_scoring=0,r2_scans=0)
                    else:
                        from experiments.semantic_feasible_hybrid.postseal import assess
                        observations=assess(study,{n:decode(b) for n,b in prepared.items()},state,root)
                    flow['postseal']=put(root,observations);save()
                observations=get(root,flow['postseal']);flow['closed']=True;save()
    except (Exception,KeyboardInterrupt) as exc:
        failure=type(exc).__name__+': '+str(exc)
        if (root/'planning/planning.jsonl').exists():state=read(root/'planning/planning.jsonl')[1]
    bindings=dict(bindings,runtime=resources.runtime)
    return export(study,state,root,output,bindings=bindings,failure=failure,observations=observations,scripted=scripted)


def hosted_run(input_path,folder,output,*,local_runtime,resume=False):
    from experiments.semantic_feasible_hybrid.runtime import Resources
    from experiments.catalog_bound_keyed_v5.admission import admit_gpu
    from experiments.catalog_bound_keyed_v5.diagnostics import Diagnostics
    study,prepared,meta=load_pair(input_path);root=Path(folder)
    require(root.name=='comp-2718','FRESH_HYB_SEM_ROOT')
    require(not Path(output).resolve().is_relative_to(root.resolve()),'OUTPUT_OUTSIDE_ROOT')
    claim=dict(source_identity=meta['source_binding']['identity'],input_sha256=sha(Path(input_path).read_bytes()),
               experiment='BOUNDED-ROSTER-COMPOSITION',study_identity=identity(study))
    if not resume:root.mkdir(parents=True,exist_ok=False);exact(root/'ROOT_CLAIM.json',raw(claim))
    else:require(decode((root/'ROOT_CLAIM.json').read_bytes())==claim,'SAME_PAIR_RESUME_ONLY')
    diagnostics=Diagnostics(output);resources=Resources(local_runtime,output,diagnostics=diagnostics)
    bindings=dict(claim,source_binding=meta['source_binding'],provisioning_diagnostics=diagnostics.records)
    try:
        for n,b in prepared.items():exact(root/'ORIGINALS'/(n+'.prepared.json'),b)
        for n,r in study['inputs'].items():exact(root/'frozen-inputs'/(n+'.json'),raw(r))
        exact(root/'FROZEN.jsonl',(ROOT/'comp_data/FROZEN.jsonl').read_bytes())
        bindings['neutral_sha256']=meta['neutral_sha256']
        resources.prepare_cuda(admit_gpu(diagnostics));diagnostics.root_claimed=True
        depfile=Path(output)/'dependency-receipt.json'
        if depfile.exists():bindings['owner_dependencies']=decode(depfile.read_bytes())
        return execute(study,prepared,root,output,resources,bindings)
    except (Exception,KeyboardInterrupt) as exc:
        state=read(root/'planning/planning.jsonl')[1] if (root/'planning/planning.jsonl').exists() else None
        return export(study,state,root,output,bindings=dict(bindings,runtime=resources.runtime),failure=type(exc).__name__+': '+str(exc))
    finally:resources.close()
