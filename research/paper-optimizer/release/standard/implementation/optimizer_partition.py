"""Public TYPE partition exchange and one ordinary constrained Optimizer episode.

Conversion/admission/export are deterministic and never create a provider.
All persisted references are exact; a broken native reference never falls back.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import argparse, json, os, time, traceback
import user_intent_adapter as a
import user_intent_state as s
from global_k54.common import read, exact, save, sha, now
from steerdec.user_intent import require, decode, digest, empty_rules, normalize_rules, check_constraints, snapshot_id
from partition_roots import original_partition

VERSION='steerdec-partition-v1'
EXTERNAL_SCHEMA='steerdec-external-partition-root-v1'
START_SCHEMA='steerdec-partition-start-v1'
EXTERNAL='EXTERNAL_PARTITION_INPUT'
# The published data-only executable, not arbitrary code supplied in a partition.
CONSUMER_SHA='9b32462e1f547edf020801446f4f821bbf293bc75a395a580319a51d08949462'


def authenticate_source(descriptor):
    from global_k54.source import prepare
    descriptor=Path(descriptor).resolve()
    with s.validation_scope() as ctx:
        if descriptor in ctx.sources:return ctx.sources[descriptor]
        s.producer(ctx)
        d=decode(descriptor.read_bytes());root=descriptor.parent
        manifest=decode((root/'manifest.json').read_bytes())
        require(manifest['schema']=='veriarch-java-b-manifest-v1','BINDING_ERROR','Published Parser-B manifest required')
        members=manifest['members']
        require({p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}==set(members)|{'manifest.json'},
                'BINDING_ERROR','Unexpected/missing published source member')
        for name,want in members.items():
            p=root/name
            require(p.resolve().is_relative_to(root) and not p.is_symlink() and
                    dict(bytes=p.stat().st_size,sha256=sha(p.read_bytes()))==want,'BINDING_ERROR','Published member changed: '+name)
        require(descriptor.name=='veriarch-input.json' and all(n in members for n in d['roles'].values()),'BINDING_ERROR','Bound descriptor roles')
        require(sha((root/d['roles']['consumer']).read_bytes())==CONSUMER_SHA,'BINDING_ERROR','Unsupported data-only consumer version')
        features,_,receipt=prepare(descriptor)
        raw=read(root/d['roles']['context'])
        require(raw['configuration']['entity_ids']==features['type_ids'] and raw['configuration']['constraints']==[],
                'BINDING_ERROR','Supported source TYPE axis and base constraints required')
        entities={}
        for line in (root/d['roles']['facts']).open(encoding='utf-8'):
            item=decode(line);row=item['record']
            if item['family']=='entities' and row.get('id') in features['type_ids']:
                require(row['id'] not in entities,'BINDING_ERROR','Duplicate source TYPE')
                # Anonymous TYPEs have canonical IDs but no Java qualified name.
                entities[row['id']]=dict(id=row['id'],name=row['name'],fqn=row.get('qualified_name'))
        require(set(entities)==set(features['type_ids']),'BINDING_ERROR','Complete TYPE catalog required')
        names=[dict(entities[e],handle='T'+str(i).zfill(4)) for i,e in enumerate(features['type_ids'],1)]
        auth=dict(origin=EXTERNAL,descriptor=descriptor,d=d,f=features,type_order=features['type_ids'],entities=names,source_receipt=receipt)
        ctx.sources[descriptor]=auth
        return auth


def project_identity(auth):
    return dict(preparation_id=auth['d']['preparation_id'],descriptor_sha256=sha(auth['descriptor'].read_bytes()))


def normalize(payload,auth):
    """Validate the original lists first. Membership never creates any rule."""
    import jsonschema
    if isinstance(payload, dict) and payload.get('schema_version') == 'veriarch-partition-v1':
        payload = dict(payload, schema_version=VERSION)
    jsonschema.validate(payload,read(a.RELEASE/'partition/partition.schema.json'))
    require(payload['project']==project_identity(auth),'SOURCE_MISMATCH','Exact admitted project identity required')
    axis=auth['type_order'];universe=set(axis);seen=set();owners={};catalog=[];services=set()
    for row in payload['services']:
        sid=row['id']
        require(sid.strip() and sid not in services,'INVALID_PARTITION','Empty/duplicate service ID: '+sid)
        services.add(sid)
        require(row.get('name',sid).strip(),'INVALID_PARTITION','Empty service display name')
        local=set()
        for entity in row['entities']:
            require(entity in universe,'INVALID_PARTITION','Unknown canonical TYPE: '+entity)
            require(entity not in local and entity not in seen,'INVALID_PARTITION','Duplicate membership: '+entity)
            local.add(entity);seen.add(entity);owners[entity]=sid
        catalog.append(dict(id=sid,name=row.get('name',sid)))
    require(seen==universe,'INVALID_PARTITION',{'missing_TYPEs':sorted(universe-seen)})
    rules=normalize_rules(payload.get('constraints',empty_rules()),axis,services)
    require(not check_constraints(owners,rules),'CONFLICT',{'ownership_violations':check_constraints(owners,rules)})
    # This is the retained native mass guard, not Maker's K-selection prior.
    sizes=Counter(owners.values());profile=auth['d']['future_profile']
    require(min(sizes.values())>=profile['minimum_service_mass'] and
            max(sizes.values())<=len(axis)//profile['maximum_mass_denominator'],
            'NATIVE_GUARD','Supplied service masses violate the retained native guard')
    return dict(assignment={e:owners[e] for e in axis},catalog=sorted(catalog,key=lambda x:x['id']),rules=rules)


def attach_partition(auth,normalized):
    from steerdec.pilot_contracts import PilotConfig
    cfg=PilotConfig(auth['type_order'],[r['id'] for r in normalized['catalog']])
    return dict(auth,partition_configuration=cfg.to_dict(),partition_assignment=[dict(entity_id=e,service_id=normalized['assignment'][e]) for e in auth['type_order']])


def public_content(parent):
    axis=[r['id'] for r in parent['entities']]
    return dict(schema_version=VERSION,project=project_identity(parent['auth']),
        services=[dict(row,entities=[e for e in axis if parent['assignment'][e]==row['id']]) for row in parent['catalog']],
        constraints=parent['rules'])


def payload_agrees(normalized,parent):
    require(normalized['assignment']==parent['assignment'] and normalized['rules']==parent['rules'] and
            normalized['catalog']==sorted(parent['catalog'],key=lambda x:x['id']),
            'BINDING_ERROR','Public payload differs from the authenticated selected state')


def validate(project,partition):
    with s.validation_scope():
        auth=authenticate_source(project);path=Path(partition).resolve();payload=decode(path.read_bytes());normalized=normalize(payload,auth)
        parent=None
        if 'native_state' in payload:
            require('constraints' in payload,'BINDING_ERROR','Known states must explicitly retain all active constraints')
            ref=payload['native_state'];target=a.checked_reference(ref,path);parent=a.load_parent(target)
            require(project_identity(parent['auth'])==project_identity(auth),'BINDING_ERROR','Native state project mismatch')
            require('revision_id' not in ref or ref['revision_id']==parent['revision_id'],'BINDING_ERROR','Native revision mismatch')
            payload_agrees(normalized,parent)
        return dict(auth=auth,payload=dict(payload, schema_version=VERSION),normalized=normalized,parent=parent,path=path)


def export(from_state,destination):
    with s.validation_scope():
        parent=a.load_parent(from_state);destination=Path(destination).resolve()
        payload=public_content(parent)
        payload['native_state']=dict(a.reference(parent['path'],destination),revision_id=parent['revision_id'])
        exact(destination,payload)
        imported=validate(parent['auth']['descriptor'],destination)['parent']
        require(imported['revision_id']==parent['revision_id'],'BINDING_ERROR','Export readback revision')
        return payload


def catalog(project):
    auth=authenticate_source(project)
    return dict(schema_version=VERSION,project=project_identity(auth),
        entities=[{k:r[k] for k in ('id','name','fqn')} for r in auth['entities']],
        template=dict(schema_version=VERSION,project=project_identity(auth),services=[],constraints=empty_rules()),
        guidance='Fill services with every listed TYPE exactly once; the empty template is deliberately not a valid partition.')


def convert_fqn(project,mapping,destination):
    """Mapping uses the same services list, with exact FQNs instead of TYPE IDs."""
    with s.validation_scope():
        auth=authenticate_source(project);source=decode(Path(mapping).read_bytes())
        require(type(source) is dict and set(source)=={'services'},'INVALID_PARTITION','FQN mapping requires only services; add canonical rules after conversion')
        by_name={}
        for row in auth['entities']:by_name.setdefault(row['fqn'],[]).append(row['id'])
        rows=deepcopy(source['services'])
        require(type(rows) is list,'INVALID_PARTITION','Service list required')
        for row in rows:
            require(type(row) is dict and {'id','entities'}<=set(row)<={'id','entities','name'} and type(row['entities']) is list,
                    'INVALID_PARTITION','Exact service mapping fields required')
            converted=[]
            for fqn in row['entities']:
                require(type(fqn) is str and len(by_name.get(fqn,[]))==1,'INVALID_PARTITION','Unknown/ambiguous exact FQN: '+str(fqn))
                converted.append(by_name[fqn][0])
            row['entities']=converted
        payload=dict(schema_version=VERSION,project=project_identity(auth),services=rows,constraints=empty_rules())
        normalized=normalize(payload,auth)
        temp=dict(normalized,auth=auth,entities=auth['entities'])
        answer=public_content(temp);exact(destination,answer);return answer


def bind_receipt(value,path,ctx,auth):
    original=ctx.checked(value['original_consumer_bind'],path);receipt=ctx.checked(value['original_consumer_receipt'],path)
    r=read(receipt)
    require(r['returncode']==0 and r['data_only'] is True and r['output_sha256']==ctx.read(original)[0] and
            r['descriptor_sha256']==project_identity(auth)['descriptor_sha256'],'BINDING_ERROR','Exact frozen consumer receipt')
    a.validate_original(read(original),auth)
    return original,receipt


def root_identity(normalized,auth,namespace,producer):
    lineage=dict(descriptor_sha256=project_identity(auth)['descriptor_sha256'],external_partition_sha256=digest(normalized))
    content=snapshot_id(normalized['assignment'],normalized['catalog'],normalized['rules'],lineage)
    revision=digest(dict(schema=EXTERNAL_SCHEMA,content_snapshot_id=content,submission_namespace=namespace,producer_sha256=producer))
    return lineage,content,revision


def validate_external(path,value,ctx):
    require(value.get('record_hash')==digest({k:v for k,v in value.items() if k!='record_hash'}) and value['origin']==EXTERNAL,
            'BINDING_ERROR','External root record hash/origin')
    require(value['producer_sha256']==s.producer(ctx)[1],'BINDING_ERROR','External producing release')
    descriptor=ctx.checked(value['project'],path);payload_path=ctx.checked(value['partition'],path)
    auth=authenticate_source(descriptor);payload=decode(payload_path.read_bytes())
    require('native_state' not in payload,'BINDING_ERROR','External root cannot impersonate a native reference')
    normalized=normalize(payload,auth);auth=attach_partition(auth,normalized)
    lineage,content,revision=root_identity(normalized,auth,value['submission_namespace'],value['producer_sha256'])
    require(value['state']==normalized and value['lineage']==lineage and value['base_snapshot_id']==content and value['revision_id']==revision,
            'BINDING_ERROR','External root content/revision')
    original,receipt=bind_receipt(value,path,ctx,auth);bound_path=ctx.checked(value['derived_binding'],path)
    expected=a.derive_binding(read(original),normalized,revision,lineage,origin=EXTERNAL)
    require(read(bound_path)==expected,'BINDING_ERROR','Exact external native derivation')
    from steerdec.vgr_import import restore
    restore(expected['snapshot'],{})
    return dict(normalized,path=path,record=value,auth=auth,entities=auth['entities'],lineage=lineage,
        base_snapshot_id=content,revision_id=revision,kind=EXTERNAL,root_kind=EXTERNAL,root_manifest=path,
        original_bind=original,original_receipt=receipt,derived_binding=bound_path,Q_exact=expected['snapshot']['start']['parent_Q'],producer='current')


def admit(project,partition,out):
    from va.receiver import invoke
    with s.validation_scope() as ctx:
        data=validate(project,partition)
        if data['parent'] is not None:return data['parent']
        out=Path(out).resolve();stage=out.with_name(out.name+'.staging')
        require(not out.exists() and not stage.exists(),'OUTPUT_EXISTS','Fresh external-root output required')
        auth=attach_partition(data['auth'],data['normalized']);source=s.producer(ctx)[1]
        lineage,content,revision=root_identity(data['normalized'],auth,str(out),source)
        stage.mkdir(parents=True);exact(stage/'PARTITION.json',data['payload'])
        cfg,owners=original_partition(auth)
        bound,_=invoke(auth['descriptor'],stage/'original-consumer','bind',runtime_root=a.RELEASE/'code/consumer_runtime',configuration=cfg,assignment=owners)
        a.validate_original(bound,auth)
        derived=a.derive_binding(bound,data['normalized'],revision,lineage,origin=EXTERNAL)
        exact(stage/'DERIVED_BINDING.json',derived);marker=stage/'EXTERNAL_ROOT.json'
        value=dict(schema=EXTERNAL_SCHEMA,origin=EXTERNAL,producer_sha256=source,submission_namespace=str(out),
            project=a.reference(auth['descriptor'],marker),partition=a.reference(stage/'PARTITION.json',marker),state=data['normalized'],
            lineage=lineage,base_snapshot_id=content,revision_id=revision,
            original_consumer_bind=a.reference(stage/'original-consumer/bind.json',marker),
            original_consumer_receipt=a.reference(stage/'original-consumer/bind-receipt.json',marker),
            derived_binding=a.reference(stage/'DERIVED_BINDING.json',marker),published_UTC=now())
        value['record_hash']=digest(value);exact(marker,value);a.load_parent(marker)
        os.replace(stage,out)
        return a.load_parent(out/'EXTERNAL_ROOT.json')


def start_revision(parent,request_id,source):
    return digest(dict(schema=START_SCHEMA,parent_revision=parent['revision_id'],request_id=request_id,
                       base_snapshot_id=parent['base_snapshot_id'],producer_sha256=source))


def validate_start(path,value,parent,ctx):
    require(value['origin']==a.PARTITION_START and value['producer_sha256']==s.producer(ctx)[1] and
            value['parent_revision']==parent['revision_id'] and value['base_snapshot_id']==parent['base_snapshot_id'] and value['lineage']==parent['lineage'],
            'BINDING_ERROR','Partition start identity')
    revision=start_revision(parent,value['request_id'],value['producer_sha256'])
    require(value['revision_id']==revision,'BINDING_ERROR','Partition start revision')
    original,receipt=bind_receipt(value,path,ctx,parent['auth']);bound_path=ctx.checked(value['derived_binding'],path)
    expected=a.derive_binding(read(original),parent,revision,parent['lineage'],origin=a.PARTITION_START)
    require(read(bound_path)==expected,'BINDING_ERROR','Exact selected owners/rules/current native derivation')
    result=dict(parent,path=path,record=value,kind=a.PARTITION_START,revision_id=revision,producer='current',
                original_bind=original,original_receipt=receipt,derived_binding=bound_path,Q_exact=expected['snapshot']['start']['parent_Q'])
    result.pop('historical_reader',None)
    return result


def publish_start(parent,out,request_id):
    from va.receiver import invoke
    from steerdec.vgr_import import restore
    with s.validation_scope() as ctx:
        out=Path(out).resolve();stage=out.with_name(out.name+'.staging')
        require(not out.exists() and not stage.exists(),'OUTPUT_EXISTS','Fresh episode output required')
        source=s.producer(ctx)[1];revision=start_revision(parent,request_id,source);stage.mkdir(parents=True)
        if parent.get('original_bind'):original_path=parent['original_bind'];receipt_path=parent['original_receipt'];bound=read(original_path)
        else:
            cfg,owners=original_partition(parent['auth'])
            bound,_=invoke(parent['auth']['descriptor'],stage/'original-consumer','bind',runtime_root=a.RELEASE/'code/consumer_runtime',configuration=cfg,assignment=owners)
            original_path=stage/'original-consumer/bind.json';receipt_path=stage/'original-consumer/bind-receipt.json'
        a.validate_original(bound,parent['auth'])
        derived=a.derive_binding(bound,parent,revision,parent['lineage'],origin=a.PARTITION_START);restore(derived['snapshot'],{})
        exact(stage/'DERIVED_BINDING.json',derived);marker=stage/'PARTITION_START.json'
        value=dict(schema=START_SCHEMA,origin=a.PARTITION_START,producer_sha256=source,request_id=request_id,revision_id=revision,
            selected_parent=a.reference(parent['path'],marker),parent_revision=parent['revision_id'],lineage=parent['lineage'],base_snapshot_id=parent['base_snapshot_id'],
            original_consumer_bind=a.reference(original_path,marker),original_consumer_receipt=a.reference(receipt_path,marker),
            derived_binding=a.reference(stage/'DERIVED_BINDING.json',marker),published_UTC=now())
        value['record_hash']=digest(value);exact(marker,value);a.load_parent(marker);os.replace(stage,out)
        return a.load_parent(out/'PARTITION_START.json')


def run_state(from_state,out,cache):
    """One explicit request. A completed duplicate reuses; uncertain work stops."""
    from steerdec.v3_journal import writer_lock
    with s.validation_scope() as ctx:
        selected=a.load_parent(from_state);out=Path(out).resolve();source=s.producer(ctx)[1]
        request_id=digest(dict(route=VERSION,selected_revision=selected['revision_id'],namespace=str(out),producer=source))
        if out.exists():
            start=a.load_parent(out/'PARTITION_START.json',allow_own_active=True)
            require(start['record']['request_id']==request_id and a.checked_reference(start['record']['selected_parent'],start['path'])==Path(from_state).resolve(),
                    'DUPLICATE_MISMATCH','Output belongs to another partition request')
            require((out/'OPTIMIZER_RESULT_STATE.json').exists(),'UNKNOWN_NOT_REISSUED','Existing incomplete episode is never reissued')
            final=a.load_parent(out/'OPTIMIZER_RESULT_STATE.json')
            require(a.checked_reference(final['record']['edited_parent'],final['path'])==start['path'],'BINDING_ERROR','Completed request start')
            return dict(status='REUSED_COMPLETE',next_state=str(final['path']),revision_id=final['revision_id'],new_model_calls=0)
        resources=None;tick=time.perf_counter()
        def close():
            nonlocal resources
            if resources is not None:previous=resources;resources=None;previous[3]()
        with writer_lock(out.with_name(out.name+'.partition')):
            require(sha(Path(from_state).read_bytes())==selected['artifact_sha256'],'STALE_BASE','Selected manifest changed')
            # Admission, current cold restore and authority all precede provider setup.
            start=publish_start(selected,out,request_id)
            m,source_dir,_,_=a.prepare_native(start,out/'optimizer')
            try:
                from r2_pair.cli import provider
                resources=provider(Path(cache),out/'provider')
                answer=a.execute_native(selected,start,out,m,source_dir,resources,close)
                exact(out/'TIMING.json',dict(seconds=time.perf_counter()-tick,completed_UTC=now(),translation_calls=0))
                return answer
            except BaseException as exc:
                save(out/'PARTITION_STATUS.json',dict(status=getattr(exc,'status','FAILED'),detail=str(exc),traceback=traceback.format_exc(),retry=False))
                raise
            finally:close()


def run(project,partition,out,cache):
    with s.validation_scope():
        data=validate(project,partition);parent=data['parent'];out=Path(out).resolve()
        if parent is None:
            root=out.with_name(out.name+'.input')
            if root.exists():
                parent=a.load_parent(root/'EXTERNAL_ROOT.json');payload_agrees(data['normalized'],parent)
                require(project_identity(parent['auth'])==project_identity(data['auth']),'SOURCE_MISMATCH','Existing request project')
            else:parent=admit(project,partition,root)
        return run_state(parent['path'],out,cache)


def summary(parent):
    return dict(path=str(parent['path']),revision_id=parent['revision_id'],base_snapshot_id=parent['base_snapshot_id'],
                origin=parent['kind'],Q_exact=parent['Q_exact'],N=len(parent['assignment']),K=len(parent['catalog']),model_calls=0)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    for mode in ('catalog','validate','admit','run','convert-fqn'):
        q=sub.add_parser(mode);q.add_argument('--project',type=Path,required=True)
        if mode in ('validate','admit','run'):q.add_argument('--partition',type=Path,required=True)
        if mode=='convert-fqn':q.add_argument('--mapping',type=Path,required=True)
        if mode!='validate':q.add_argument('--out',type=Path,required=True)
        if mode=='run':q.add_argument('--cache',type=Path,required=True)
    for mode in ('export','run-state'):
        q=sub.add_parser(mode);q.add_argument('--from-state',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
        if mode=='run-state':q.add_argument('--cache',type=Path,required=True)
    args=p.parse_args()
    if args.mode=='catalog':answer=catalog(args.project);exact(args.out,answer)
    elif args.mode=='validate':
        v=validate(args.project,args.partition);answer=dict(status='VALID',model_calls=0,known_state=None if v['parent'] is None else summary(v['parent']),N=len(v['normalized']['assignment']),K=len(v['normalized']['catalog']),native_bind='Use admit for the full frozen/current native bind and cold restore')
    elif args.mode=='admit':answer=summary(admit(args.project,args.partition,args.out))
    elif args.mode=='export':answer=export(args.from_state,args.out)
    elif args.mode=='convert-fqn':answer=convert_fqn(args.project,args.mapping,args.out)
    elif args.mode=='run-state':answer=run_state(args.from_state,args.out,args.cache)
    else:answer=run(args.project,args.partition,args.out,args.cache)
    print(json.dumps(answer,ensure_ascii=False,sort_keys=True),flush=True)


if __name__=='__main__':main()
