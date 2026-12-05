"""Admit the exact pair/runtime, run bounded construction, seal, then observe once."""
from pathlib import Path
import zipfile,sys
from .contract import raw,decode,sha,identity,require
from .profile import PROFILE,ROOT
from .study import validate,authorization
from .solver import dependency_receipt
from .runner import plan_or_resume
from .export import export
from experiments.boundary_planner.ledger import exact,put,get,read,writer_lock,JournalWriter

ROOT_NAME='hyb-sf1-2718'

def load_pair(path):
    with zipfile.ZipFile(path) as z:
        mf=decode(z.read('MANIFEST.json'));names=z.namelist()
        require(len(names)==len(set(names)) and set(names)==set(mf['files'])|{'MANIFEST.json'},'PAIR_MEMBER_ROSTER')
        for n,r in mf['files'].items():
            b=z.read(n);require(r==dict(bytes=len(b),sha256=sha(b)),'PAIR_MEMBER_HASH:'+n)
        study=decode(z.read('STUDY.json'));auth=decode(z.read('AUTHORIZATION.json'));meta=decode(z.read('bundle.json'))
        ready=decode(z.read('READINESS.json'));capacity=decode(z.read('CAPACITY.json'))
        prepared={n:z.read('PROJECTS/'+n+'.prepared.json') for n in study['project_order']}
        for n,p in study['projects'].items():require(decode(z.read('PROJECTS/'+n+'.plan.json'))==p,'EXACT_PLAN_MEMBER')
    validate(study);require(auth==authorization(study),'HYB_OWNER_AUTHORITY')
    require(meta['default_enabled'] is True and meta['study_identity']==identity(study) and ready['status']=='PASS','ENABLED_MATCHED_PAIR')
    require(ready['profile']==PROFILE and capacity['status']=='PASS','QUALIFIED_HYBRID_PROFILE')
    binding=meta['source_binding'];require(binding['identity']==identity(binding['files']),'SOURCE_BINDING')
    require(capacity['source_identity']==binding['identity'],'CAPACITY_SOURCE_BINDING')
    for n,h in binding['files'].items():require(sha((ROOT/n).read_bytes())==h,'IMPORTED_SOURCE_IDENTITY:'+n)
    for n,m in list(sys.modules.items()):
        if n in ('steerdec','experiments') or n.startswith(('steerdec.','experiments.')):
            origin=getattr(m,'__file__',None)
            if origin:require(Path(origin).resolve().is_relative_to(ROOT.resolve()),'CURRENT_MODULE_ORIGIN:'+n)
    for n,p in study['projects'].items():
        require(sha(prepared[n])==p['prepared_sha256'],'BOUND_PREPARED')
        data=decode(prepared[n]);original=data['snapshot']['input']['original']
        require(original['context']['configuration']==p['configuration'],'PREPARED_ORIGINAL_CONFIGURATION')
        require(data['source_identity']==p['source_identity'],'PREPARED_SOURCE_IDENTITY')
        guard=original['contract']
        require(guard['guard_policy']=='absolute_state_entity_occupancy_only' and guard['guard_min_lexical_s'] is None,'UNSUPPORTED_ORIGINAL_GUARD')
        require((guard['guard_min_service_size'],guard['guard_max_service_size'])==(p['occupancy']['min'],p['occupancy']['max']),'ORIGINAL_OCCUPANCY')
        for rule in p['configuration']['constraints']:
            fields={'type','entity_a','entity_b'} if rule['type']=='must_separate' else {'type','entity_ids'}
            require(rule['type'] in ('must_separate','must_co_locate') and set(rule)==fields,'UNSUPPORTED_CONSTRAINT')
    return study,auth,meta,prepared

def open_root(folder,study,meta,input_hash,*,resume=False):
    root=Path(folder);require(root.name==ROOT_NAME,'HYB_FRESH_ROOT_NAME')
    claim=dict(study_identity=identity(study),source_identity=meta['source_binding']['identity'],input_sha256=input_hash,profile=PROFILE)
    if not resume:
        root.mkdir(parents=True,exist_ok=False);exact(root/'ROOT_CLAIM.json',raw(claim))
    else:
        require(root.is_dir() and decode((root/'ROOT_CLAIM.json').read_bytes())==claim,'RESUME_EXACT_PAIR')
        from experiments.catalog_bound_keyed_v5.roots import policies
        infra=read(root/'profile-preflight.jsonl')[1] if (root/'profile-preflight.jsonl').exists() else {}
        planning=read(root/'planning/planning.jsonl')[1] if (root/'planning/planning.jsonl').exists() else None
        require(policies(infra,planning)[0]=='RECOVERABLE_UNCHANGED_PAIR','TERMINAL_OR_AMBIGUOUS_NO_RESTART')
    return root

def hosted_run(input_path,folder,output,*,local_runtime,resume=False):
    from .runtime import Resources
    from experiments.catalog_bound_keyed_v5.admission import admit_gpu
    from experiments.catalog_bound_keyed_v5.diagnostics import Diagnostics
    study,auth,meta,prepared=load_pair(input_path)
    dependencies=dependency_receipt()
    bindings=dict(input_sha256=sha(Path(input_path).read_bytes()),source_binding=meta['source_binding'],
        study_identity=identity(study),protocol_identity=study['protocol_identity'],dependencies=dependencies)
    require(not Path(output).resolve().is_relative_to(Path(folder).resolve()),'DIAGNOSTICS_OUTSIDE_SCIENTIFIC_ROOT')
    if Path(folder).exists() and not resume:raise FileExistsError('EXISTING_ROOT_STOP')
    diagnostics=Diagnostics(output);resources=Resources(local_runtime,output,diagnostics=diagnostics)
    root=None;state=None
    try:
        admission=admit_gpu(diagnostics);resources.prepare_cuda(admission)
        root=open_root(folder,study,meta,bindings['input_sha256'],resume=resume);diagnostics.root_claimed=True
        for n,b in prepared.items():exact(root/'bound-inputs'/(n+'.json'),b)
        path=root/'execution.jsonl'
        with writer_lock(path):
            recovered,flow=read(path) if path.exists() else (None,None)
            if flow:require(flow['claim']==identity(bindings),'EXECUTION_CLAIM')
            with JournalWriter(path,recovered=recovered) as writer:
                if flow is None:flow=dict(claim=identity(bindings),planning=None,postseal=None,closed=False)
                def save():writer.append('checkpoint',flow)
                save()
                if not flow['planning']:
                    state=plan_or_resume(study,prepared,auth,root/'planning',resources=resources,source_identity=meta['source_binding']['identity'])
                    flow['planning']=put(root,state);save()
                state=get(root,flow['planning'])
                require(state['sealed'],'GLOBAL_SEAL_REQUIRED')
                if not flow['postseal']:
                    from .postseal import assess
                    result=assess(study,{n:decode(b) for n,b in prepared.items()},state,root)
                    flow['postseal']=put(root,result);save()
                flow['closed']=True;save()
                bindings['runtime']=resources.runtime
                bindings['provisioning_diagnostics']=diagnostics.records
                depfile=Path(output)/'dependency-receipt.json'
                if depfile.exists():bindings['owner_dependencies']=decode(depfile.read_bytes())
                return export(study,state,root,output,bindings=bindings,diagnostics=get(root,flow['postseal']))
    except (Exception,KeyboardInterrupt) as exc:
        if root and (root/'planning/planning.jsonl').exists():state=read(root/'planning/planning.jsonl')[1]
        bindings['runtime']=resources.runtime
        bindings['provisioning_diagnostics']=diagnostics.records
        return export(study,state,root or folder,output,bindings=bindings,failure=type(exc).__name__+': '+str(exc))
    finally:resources.close()
