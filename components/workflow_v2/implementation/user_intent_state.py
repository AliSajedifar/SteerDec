"""Immutable continuation records and iterative authenticated ancestry.

No provider, model, candidate scan or automatic cycle is invoked here.
Historical records are read by the pinned standard or V1.2/V1.1 producer.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import json, os, subprocess, sys
import user_intent_adapter as a
from global_k54.common import read, sha, exact, now, digest as file_digest
from steerdec.user_intent import require, digest, snapshot_id, apply, empty_rules, check_constraints

EDIT_V2='steerdec-user-edited-start-v2'
RESULT_V2='steerdec-optimizer-result-state-v2'
RESULT_ORIGIN='VERIFIED_OPTIMIZER_ENDPOINT'
LEGACY_SHA='e165366a5032ee08ee05ae1f57800a01283cd4b46a8604564257b5e2e2f2269c'
PREVIOUS_SHA='6c92433f56b5f040012f5f9362c3fa98b809b00a1e2211f8fc56478c27c44ed7'
STANDARD_V1_SHA='4c102112a7cc93e9645856ff768a74be80d27d062a526c492ec290f2a45f873f'
from partition_roots import root_field, root_path
_scope=ContextVar('user_intent_validation_scope',default=None)


class Validation:
    def __init__(self):
        self.files={};self.objects={};self.parents={};self.producers={};self.endpoints={}
        self.sources={};self.counts=dict(file_reads=0,parent_validations=0,legacy_processes=0)

    def bytes(self,path):
        path=Path(path).resolve()
        if path not in self.files:
            data=path.read_bytes();self.files[path]=(sha(data),data);self.counts['file_reads']+=1
        return self.files[path]

    def read(self,path):
        path=Path(path).resolve();h,data=self.bytes(path)
        if path not in self.objects:self.objects[path]=a.decode(data)
        return h,self.objects[path]

    def checked(self,ref,base):
        require(set(ref)=={'path','sha256'},'BINDING_ERROR','Exact reference required')
        p=a.resolve_path(base,ref['path'])
        require(self.bytes(p)[0]==ref['sha256'],'BINDING_ERROR','Referenced bytes changed: '+str(p))
        return p


@contextmanager
def validation_scope():
    existing=_scope.get()
    if existing is not None:
        yield existing;return
    token=_scope.set(Validation())
    try:yield _scope.get()
    finally:_scope.reset(token)


def producer(ctx,legacy=False):
    key='legacy' if legacy else 'current'
    if key not in ctx.producers:
        marker=a.RELEASE/'metadata/RELEASE_IDENTITIES.json'
        if legacy:
            config=a.RELEASE/'metadata/LEGACY_V11.json'
            marker=ctx.checked(read(config)['manifest'],config)
            require(ctx.read(marker)[0]==LEGACY_SHA,'BINDING_ERROR','Only the pinned V1.1 historical producer is supported')
        h,m=ctx.read(marker);release=marker.parents[1]
        for name,want in m['files'].items():
            p=(release/name).resolve()
            require(p.is_relative_to(release) and sha(p.read_bytes())==want,'BINDING_ERROR','Producer source bytes: '+name)
        ctx.producers[key]=(release,h)
    return ctx.producers[key]


def legacy_call(ctx,action,parent,**kw):
    release,h=producer(ctx,True)
    fields=['path','record','assignment','catalog','rules','entities','lineage','base_snapshot_id','maker_manifest',
            'kind','original_bind','original_receipt','derived_binding','Q_exact','revision_id']
    data={k:parent[k] for k in fields if k in parent}
    data['authentication']=dict(descriptor=parent['auth']['descriptor'],baseline=parent['auth']['base'],
                                run_id=read(parent['maker_manifest'])['baseline_run_id'])
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join([str(release/'implementation'),str(release/'code')]))
    worker=a.RELEASE/'implementation/user_intent_legacy.py'
    ctx.counts['legacy_processes']+=1
    result=subprocess.run([sys.executable,str(worker),str(release)],input=json.dumps(dict(action=action,parent=data,**kw),default=str),
                          text=True,capture_output=True,env=env,check=False)
    require(result.returncode==0,'BINDING_ERROR','Historical V1.1 validation failed: '+result.stderr[-3000:])
    return json.loads(result.stdout)


def previous_parent(ctx, path, allow_own_active, producer_hash):
    """Use the exact original native reader, including its own predecessor chain."""
    if producer_hash == STANDARD_V1_SHA:
        config, expected = 'LEGACY_STANDARD.json', STANDARD_V1_SHA
    else:
        config, expected = 'LEGACY_V12.json', PREVIOUS_SHA
    if expected not in ctx.producers:
        config = a.RELEASE/'metadata'/config
        marker = ctx.checked(read(config)['manifest'], config)
        h, manifest = ctx.read(marker)
        release = marker.parents[1]
        require(h == expected, 'BINDING_ERROR', 'Unexpected historical reader')
        for name, want in manifest['files'].items():
            source = (release/name).resolve()
            require(source.is_relative_to(release) and sha(source.read_bytes()) == want,
                    'BINDING_ERROR', 'Historical source bytes: ' + name)
        ctx.producers[expected] = (release, h)
    release, _ = ctx.producers[expected]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join([str(release/'implementation'),str(release/'code')]))
    ctx.counts['legacy_processes']+=1
    result=subprocess.run([sys.executable,str(a.RELEASE/'implementation/user_intent_previous.py'),str(release)],
        input=json.dumps(dict(path=str(path),allow_own_active=allow_own_active)),text=True,capture_output=True,env=env,check=False)
    require(result.returncode==0,'BINDING_ERROR','Pinned previous producer validation failed: '+result.stderr[-3000:])
    parent=json.loads(result.stdout)
    for key in ('path','maker_manifest','root_manifest','original_bind','original_receipt','derived_binding'):
        if key in parent:parent[key]=Path(parent[key])
    for key in ('descriptor','base'):
        if key in parent['auth']:parent['auth'][key]=Path(parent['auth'][key])
    # Historical readers remain authoritative for native replay. Selection by
    # a current route additionally requires today's source and completion rules.
    from prepared_input import pair
    if 'maker_manifest' in parent:
        from single_adapter import authenticate
        marker = parent['maker_manifest']
        row = ctx.read(marker)[1]
        checked = authenticate(ctx.checked(row['descriptor'], marker), a.resolve_path(marker, row['baseline']),
                               row['baseline_run_id'])
        require(file_digest(checked['seal']) == row['seal_sha256'], 'BINDING_ERROR', 'Historical Maker seal')
        parent['auth'].update(pair(checked))
    else:
        from prepared_input import admit, check_features
        auth = parent['auth']
        original = admit(auth['descriptor'])
        check_features(original, auth['f'], auth['source_receipt'])
        auth.update(pair(original))
    parent['historical_reader'] = expected
    return parent


def creation_scope(parent,request_id):
    require(type(request_id) is str and len(request_id)==64,'BINDING_ERROR','Immutable submitted-request identity required')
    return digest(dict(version='user-edit-scope-v2',parent_revision=parent['revision_id'],request_id=request_id))


def edit_revision(parent,request_id,plan,content,source):
    return digest(dict(schema=EDIT_V2,parent_revision=parent['revision_id'],request_id=request_id,
                       plan_sha256=digest(plan),content_snapshot_id=content,producer_sha256=source))


def revision_hash(record):
    return digest({k:v for k,v in record.items() if k not in {'revision_id','record_hash','published_UTC'}})


def maker(path,value,ctx):
    from single_adapter import authenticate
    from steerdec.pilot_contracts import PilotConfig,PilotState
    from steerdec.weighted_representation import WeightedGraph,verify_weighted_endpoint
    from steerdec.user_intent import canonical
    fields = {'schema', 'descriptor', 'baseline', 'baseline_run_id', 'seal_sha256'}
    if value['schema'] == a.MAKER_SCHEMA:
        fields.add('completion')
    require(set(value) == fields, 'BINDING_ERROR', 'Exact Maker parent manifest required')
    descriptor=ctx.checked(value['descriptor'],path)
    auth=authenticate(descriptor,a.resolve_path(path,value['baseline']),value['baseline_run_id'])
    require(file_digest(auth['seal'])==value['seal_sha256'],'BINDING_ERROR','Original Maker seal changed')
    if value['schema'] == a.MAKER_SCHEMA:
        require(value['completion'] == auth['completion'], 'BINDING_ERROR', 'Maker completion changed')
    else:
        require('producer_sha256' not in auth['method'], 'BINDING_ERROR', 'Current Maker requires a bound invocation')
    entities,catalog=a.catalogs(auth);owners={r['entity_id']:r['service_id'] for r in auth['h']['assignment']}
    lineage=dict(descriptor_sha256=sha(descriptor.read_bytes()),maker_seal_sha256=file_digest(auth['seal']))
    if value['schema'] == a.MAKER_SCHEMA:
        lineage['manifest_sha256'] = auth['manifest_sha256']
    cfg=PilotConfig.from_dict(auth['h']['configuration']);state=PilotState.from_candidate(auth['d']['preparation_id'],auth['h']['assignment'],cfg)
    raw=read(descriptor.parent/auth['d']['roles']['weighted_graph'])
    # Preparation precedes Maker K selection; score its sealed assignment with
    # the authenticated Maker configuration, as the frozen consumer does.
    raw['configuration']=cfg.to_dict()
    graph=WeightedGraph(cfg,state.preparation_id,tuple((r['a'],r['b'],r['weight']) for r in raw['edges']),canonical(raw))
    q=str(verify_weighted_endpoint(graph,state))
    return dict(path=path,record=value,auth=auth,assignment=owners,catalog=catalog,rules=empty_rules(),entities=entities,lineage=lineage,
        base_snapshot_id=snapshot_id(owners,catalog,empty_rules(),lineage),maker_manifest=path,kind='ORIGINAL_MAKER_BASELINE',Q_exact=q,
        revision_id=digest(dict(schema='maker-revision-v1',manifest_sha256=ctx.read(path)[0],lineage=lineage)))


def validate_edit(path,value,parent,ctx):
    legacy=value['schema']==a.EDIT_SCHEMA
    require(value.get('origin')==a.ORIGIN,'BINDING_ERROR','EditedStart origin')
    require(value['lineage']==parent['lineage'] and value['selected_base_snapshot_id']==parent['base_snapshot_id'],'BINDING_ERROR','Selected parent lineage')
    original=ctx.checked(value['original_consumer_bind'],path);receipt_path=ctx.checked(value['original_consumer_receipt'],path)
    bound_path=ctx.checked(value['derived_binding'],path);receipt=read(receipt_path)
    require(receipt['returncode']==0 and receipt['output_sha256']==ctx.read(original)[0] and receipt['descriptor_sha256']==parent['lineage']['descriptor_sha256'],
            'BINDING_ERROR','Original consumer receipt')
    content=snapshot_id(value['edit']['assignment'],value['edit']['catalog'],value['edit']['rules'],parent['lineage'])
    require(content==value['base_snapshot_id'],'BINDING_ERROR','Edited content identity')
    if legacy:
        historical=legacy_call(ctx,'edit',parent,path=str(path))
        q=historical['Q_exact'];revision=digest(dict(schema='legacy-edit-revision-v1',artifact_sha256=ctx.read(path)[0],producer_sha256=LEGACY_SHA))
    else:
        _,source=producer(ctx)
        require(value['producer_sha256']==source and value['parent_revision']==parent['revision_id'],'BINDING_ERROR','Edit producer/parent revision')
        scope=creation_scope(parent,value['request_id'])
        expected=apply(value['plan'],parent['assignment'],parent['rules'],parent['catalog'],parent['entities'],
                       base_snapshot_id=parent['base_snapshot_id'],lineage=parent['lineage'],creation_scope=scope)
        require(expected==value['edit'],'BINDING_ERROR','Revision-scoped edit does not reproduce')
        revision=edit_revision(parent,value['request_id'],value['plan'],content,source)
        require(value['revision_id']==revision,'BINDING_ERROR','Edit revision identity')
        from intent_receipt import check_edit
        check_edit(path, value, parent)
        a.validate_original(read(original),parent['auth'])
        require(read(bound_path)==a.derive_binding(read(original),expected,revision,parent['lineage']),'BINDING_ERROR','Derived native context/source arrays changed')
        q=read(bound_path)['snapshot']['start']['parent_Q']
    result=dict(parent,path=path,record=value,assignment=value['edit']['assignment'],catalog=value['edit']['catalog'],rules=value['edit']['rules'],
                base_snapshot_id=content,kind=a.ORIGIN,original_bind=original,original_receipt=receipt_path,derived_binding=bound_path,
                Q_exact=q,revision_id=revision,producer='legacy' if legacy else 'current')
    result.pop('historical_reader',None)
    return result


def verify_native(edited,result_path,seal_path,archive_path=None):
    """Authenticate native bytes, closure, imports, and every confirmed endpoint.

    The caller chooses the exact producer environment before calling this.
    Archive relocation changes only a local locator, never historical bytes.
    """
    from r2_pair.native_export import read_native
    from steerdec.vgr_import import restore
    from steerdec.pilot_contracts import PilotState
    from steerdec.weighted_representation import verify_weighted_endpoint
    from steerdec import verifier_refinement as engine
    from steerdec.final_reference_audit import audit_export
    from r2_pair.closure import confirmed_prefix,completion
    result_path=Path(result_path);result=read(result_path);seal=read(seal_path)
    review=deepcopy(result['review']);archive=Path(archive_path) if archive_path else result_path.parent/'r2'/Path(review['path']).name
    review['path']=str(archive)
    members,audit,verified=read_native(review,evidence_root=result_path.parent/'r2',expected_root_identity=review.get('evidence_root_identity'))
    require(result['status']=='COMPLETE' and len(result['arms'])==len(audit['arms'])==1,'OPTIMIZER_INCOMPLETE','One complete native arm required')
    arm=result['arms'][0];native=next(iter(audit['arms'].values()));closure=native['closure']
    require(arm['scientifically_closed'] and closure['scientifically_closed'] and closure['terminal_audit_verified'] and closure['workflow_ended']
            and closure['termination_eligible'] and not closure['prefix_errors'] and not closure['postclosure_availability_error'],
            'OPTIMIZER_INCOMPLETE','Genuine native scientific closure required')
    require(arm['closure']==closure,'BINDING_ERROR','Result/native closure mismatch')
    m=audit['campaign_manifest'];row=m['arms'][0];bound=read(edited['derived_binding'])
    artifact_path=result_path.parent/'input'/row['member'];artifact=read(artifact_path)
    require(sha(artifact_path.read_bytes())==row['sha256'] and artifact['snapshot']==bound['snapshot'],'BINDING_ERROR','Native input is not the selected EditedStart')
    registration_path=result_path.parent/'input/pair_data/USER_INTENT_REGISTRATION.json';reg=read(registration_path)
    require(sha(registration_path.read_bytes())==m['user_intent_registration_sha256'] and reg['release_manifest_sha256']==sha((a.RELEASE/'metadata/RELEASE_IDENTITIES.json').read_bytes()),
            'BINDING_ERROR','Producing release registration')
    require(a.checked_reference(reg['edited_start'],registration_path)==Path(edited['path']).resolve(),'BINDING_ERROR','Registered EditedStart')
    require(m==read(result_path.parent/'r2/PAIR.json'),'BINDING_ERROR','Native campaign identity')
    a.validate_authority(m,result_path.parent/'input')
    folder=result_path.parent/'r2/arms'/row['arm_id']
    _,journal=engine.read_journal(folder/'campaign.jsonl')
    terminal=json.loads(audit_export(folder,journal)['TERMINAL_AUDIT.json'])
    cold_parent=dict(states=[bound['snapshot']['input']['original']['parent']],imported_Q=bound['snapshot']['start']['parent_Q'])
    project=journal['projects'][row['project']]
    prefix=confirmed_prefix(project,cold_parent,folder,engine)
    require(completion(journal,project,terminal,True,prefix)==closure,'BINDING_ERROR','Revalidated native closure differs')
    restored=restore(bound['snapshot'],{});contract=restored['contract'];cold=native['cold_import']
    require(cold['status']=='PASS' and cold['zero_used'] and cold['state_id']==restored['state'].state_id and
            cold['original_arm_binding']==bound['snapshot']['start']['original_arm_binding'],'BINDING_ERROR','Exact cold native import')
    rows=[json.loads(l) for l in members['STATES.jsonl'].splitlines() if l]
    selected=[r for r in rows if r.get('retained_endpoint') and r.get('endpoint_available')]
    require(len(selected)==1,'OPTIMIZER_INCOMPLETE','One available confirmed endpoint required')
    endpoint=selected[0];confirmed=[]
    require([r['state'] for r in rows]==prefix['states'],'BINDING_ERROR','Native export/journal confirmed states differ')
    for r in rows:
        owners={v['entity_id']:v['service_id'] for v in r['state']['assignments']}
        require(len(r['state']['assignments'])==len(owners)==len(edited['assignment']) and set(owners)==set(edited['assignment']) and
                set(owners.values())=={s['id'] for s in edited['catalog']} and not check_constraints(owners,edited['rules']),
                'BINDING_ERROR','Confirmed TYPE coverage, occupied K or active rules')
        state=PilotState.from_candidate(r['state']['preparation_id'],r['state']['assignments'],contract.graph.config)
        require(state.state_id==r['state']['state_id'] and contract.hard_valid(state) and contract.guard(state) and
                verify_weighted_endpoint(contract.graph,state)==Fraction(r['Q']['exact']) and r['initial_source_binding']==cold,
                'BINDING_ERROR','Confirmed state, exact Q or source binding')
        confirmed.append(dict(state_id=state.state_id,Q_exact=r['Q']['exact'],kind=r['kind']))
    require(endpoint['scientifically_closed'] and endpoint['closure']==closure and endpoint['state']['state_id']==arm['endpoint_state_id'] and
            endpoint['Q']==arm['endpoint_Q'] and seal['endpoint']==endpoint and seal['result_sha256']==file_digest(result) and seal['verification']==verified,
            'BINDING_ERROR','Genuine endpoint seal/result mismatch')
    return dict(endpoint=endpoint,verification=verified,confirmed=confirmed,closure=closure,
                archive_path=str(archive.resolve()),evidence_root_identity=review.get('evidence_root_identity'))


def endpoint_info(edited,result_path,seal_path,ctx,archive=None):
    key=(str(Path(result_path).resolve()),ctx.read(result_path)[0],ctx.read(seal_path)[0],edited['revision_id'])
    if key not in ctx.endpoints:
        if edited.get('producer')=='legacy':
            ctx.endpoints[key]=legacy_call(ctx,'endpoint',edited,result_path=str(result_path),seal_path=str(seal_path),archive_path=None if archive is None else str(archive))
        else:ctx.endpoints[key]=verify_native(edited,result_path,seal_path,archive)
    return ctx.endpoints[key]


def result_state(path,value,parent,ctx):
    require(parent['kind'] in (a.ORIGIN,a.PARTITION_START) and value['origin']==RESULT_ORIGIN,'BINDING_ERROR','Endpoint requires its distinct edited parent')
    require(value['parent_revision']==parent['revision_id'] and value['lineage']==parent['lineage'],'BINDING_ERROR','Endpoint parent revision/lineage')
    expected_producer=LEGACY_SHA if parent.get('producer')=='legacy' else producer(ctx)[1]
    require(value['producer_sha256']==expected_producer,'BINDING_ERROR','Endpoint producing release')
    require(ctx.checked(value[root_field(parent)],path)==root_path(parent),'BINDING_ERROR','Authenticated root reference')
    require(value['revision_id']==revision_hash(value),'BINDING_ERROR','Endpoint revision identity')
    if parent.get('producer') != 'legacy':
        episode = ctx.checked(value['episode'], path)
        require(episode == parent['path'].parent/'EPISODE.json', 'BINDING_ERROR', 'Episode owner')
        from workflow_usage import episode_work
        episode_work(parent, read(episode), None)
    result=ctx.checked(value['native_result'],path);seal=ctx.checked(value['endpoint_seal'],path);archive=ctx.checked(value['native_archive'],path)
    info=endpoint_info(parent,result,seal,ctx,archive);e=info['endpoint'];owners={v['entity_id']:v['service_id'] for v in e['state']['assignments']}
    expected=dict(assignment=owners,catalog=parent['catalog'],rules=parent['rules'],TYPEs=sorted(owners),occupied_K=len(set(owners.values())),
                  Q_exact=e['Q']['exact'],native_state_id=e['state']['state_id'])
    require(value['state']==expected and value['closure']==info['closure'] and value['evidence_root_identity']==info['evidence_root_identity'],
            'BINDING_ERROR','Manifest differs from genuine endpoint')
    require(value['selected_parent']==parent['record']['selected_parent'] if Path(path).parent==Path(parent['path']).parent else
            ctx.checked(value['selected_parent'],path)==ctx.checked(parent['record']['selected_parent'],parent['path']),
            'BINDING_ERROR','Immediate selected parent')
    sid=snapshot_id(owners,parent['catalog'],parent['rules'],parent['lineage'])
    require(value['base_snapshot_id']==sid,'BINDING_ERROR','Endpoint content identity')
    return dict(parent,path=path,record=value,assignment=owners,base_snapshot_id=sid,Q_exact=e['Q']['exact'],revision_id=value['revision_id'],kind=RESULT_ORIGIN)


def load_parent(path,*,allow_own_active=False):
    with validation_scope() as ctx:
        producer(ctx);path=Path(path).resolve();target=path;pending=[];seen_paths=set();seen_revisions=set()
        while path not in ctx.parents:
            require(path not in seen_paths,'BINDING_ERROR','Cyclic resolved parent reference');seen_paths.add(path)
            h,value=ctx.read(path);schema=value.get('schema')
            from optimizer_partition import EXTERNAL_SCHEMA,START_SCHEMA,validate_external,validate_start
            require(schema in {a.MAKER_SCHEMA,a.PREVIOUS_MAKER_SCHEMA,a.EDIT_SCHEMA,EDIT_V2,RESULT_V2,EXTERNAL_SCHEMA,START_SCHEMA},'UNSUPPORTED_STATE','Authenticated Maker, external root, start or completed endpoint required')
            if schema in (a.MAKER_SCHEMA, a.PREVIOUS_MAKER_SCHEMA):
                ctx.parents[path]=maker(path,value,ctx);break
            if schema==a.EDIT_SCHEMA or (schema in (EDIT_V2,RESULT_V2,EXTERNAL_SCHEMA,START_SCHEMA) and value.get('producer_sha256')!=producer(ctx)[1]):
                require(schema==a.EDIT_SCHEMA or value.get('producer_sha256') in (LEGACY_SHA,PREVIOUS_SHA,STANDARD_V1_SHA), 'BINDING_ERROR','Unknown producer')
                ctx.parents[path]=previous_parent(ctx,path,allow_own_active if path==target else True,value.get('producer_sha256'));break
            if schema==EXTERNAL_SCHEMA:
                ctx.parents[path]=validate_external(path,value,ctx);break
            require(value.get('record_hash')==digest({k:v for k,v in value.items() if k!='record_hash'}),'BINDING_ERROR','Immutable record hash')
            revision=value.get('revision_id') if schema!=a.EDIT_SCHEMA else h
            require(revision not in seen_revisions,'BINDING_ERROR','Cyclic revision reference');seen_revisions.add(revision)
            ref=value['edited_parent'] if schema==RESULT_V2 else value['selected_parent']
            require(a.resolve_path(path,ref['path']) not in seen_paths,'BINDING_ERROR','Cyclic resolved parent reference')
            pending.append((path,value));path=ctx.checked(ref,path)
        for path,value in reversed(pending):
            ref='edited_parent' if value['schema']==RESULT_V2 else 'selected_parent'
            parent=ctx.parents[ctx.checked(value[ref],path)]
            ctx.parents[path]=result_state(path,value,parent,ctx) if value['schema']==RESULT_V2 else validate_start(path,value,parent,ctx) if value['schema']==START_SCHEMA else validate_edit(path,value,parent,ctx)
            ctx.counts['parent_validations']+=1
        answer=ctx.parents[target]
        from prepared_input import check_pair
        check_pair(answer['auth'])
        if answer['kind'] in (a.ORIGIN,a.PARTITION_START) and (target.parent/'EPISODE.json').exists() and not allow_own_active and not answer.get('historical_reader'):
            endpoint_info(answer,target.parent/'optimizer/R2_RESULT.json',target.parent/'optimizer/ENDPOINT_SEAL.json',ctx)
        return dict(answer,artifact_sha256=ctx.read(target)[0])


def publish_result(edited_path,result_path,seal_path,destination, *, progress=None):
    with validation_scope() as ctx:
        edited=load_parent(edited_path,allow_own_active=True);destination=Path(destination).resolve()
        info=endpoint_info(edited,result_path,seal_path,ctx);endpoint=info['endpoint'];owners={r['entity_id']:r['service_id'] for r in endpoint['state']['assignments']}
        value=dict(schema=RESULT_V2,origin=RESULT_ORIGIN,edited_parent=a.reference(edited['path'],destination),parent_revision=edited['revision_id'],
            selected_parent=a.reference(ctx.checked(edited['record']['selected_parent'],edited['path']),destination),lineage=edited['lineage'],
            producer_sha256=LEGACY_SHA if edited.get('producer')=='legacy' else producer(ctx)[1],
            native_result=a.reference(result_path,destination),endpoint_seal=a.reference(seal_path,destination),native_archive=a.reference(info['archive_path'],destination),
            evidence_root_identity=info['evidence_root_identity'],closure=info['closure'],
            base_snapshot_id=snapshot_id(owners,edited['catalog'],edited['rules'],edited['lineage']),
            state=dict(assignment=owners,catalog=edited['catalog'],rules=edited['rules'],TYPEs=sorted(owners),occupied_K=len(set(owners.values())),Q_exact=endpoint['Q']['exact'],native_state_id=endpoint['state']['state_id']))
        value[root_field(edited)]=a.reference(root_path(edited),destination)
        if edited.get('producer') != 'legacy':
            from workflow_usage import episode_work
            episode = edited['path'].parent/'EPISODE.json'
            episode_work(edited, read(episode), None)
            value['episode'] = a.reference(episode, destination)
        value['revision_id']=revision_hash(value);value['record_hash']=digest(value)
        if progress is not None:
            progress.update(scientific_endpoint_complete=True, scientifically_closed=info['closure']['scientifically_closed'],
                            closure=info['closure'], endpoint_revision=value['revision_id'])
        exact(destination,value)
        return load_parent(destination)


def recover_result(path):
    "Recreate only the deterministic state pointer, under the finalizer's lock."
    out = path.parent
    starts = [out/name for name in ('PARTITION_START.json', 'EDITED_START.json') if (out/name).is_file()]
    native = out/'optimizer'
    require(path.name == 'OPTIMIZER_RESULT_STATE.json' and not path.exists() and len(starts) == 1
            and (out/'EPISODE.json').is_file() and (native/'R2_RESULT.json').is_file()
            and (native/'ENDPOINT_SEAL.json').is_file(), 'OPTIMIZER_INCOMPLETE',
            'Original start, episode, result and endpoint seal required for offline publication')
    edited = load_parent(starts[0], allow_own_active=True)
    require(not edited.get('historical_reader') and edited['kind'] in (a.ORIGIN, a.PARTITION_START)
            and edited['path'].parent == out, 'BINDING_ERROR', 'Original current native start required')
    # publish_result authenticates the campaign, closure, original inputs,
    # archive and episode reservation before the first write.
    return publish_result(starts[0], native/'R2_RESULT.json', native/'ENDPOINT_SEAL.json', path)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Read-only import of one authenticated completed native result; no model or optimizer run.')
    parser.add_argument('mode',choices=['import-result']);parser.add_argument('--edited-state',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();native=args.edited_state.parent/'optimizer'
    answer=publish_result(args.edited_state,native/'R2_RESULT.json',native/'ENDPOINT_SEAL.json',args.out)
    print(json.dumps(dict(path=str(answer['path']),revision_id=answer['revision_id'],Q_exact=answer['Q_exact'],model_calls=0)))
