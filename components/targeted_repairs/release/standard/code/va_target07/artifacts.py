"""Task07-specific seal and detached saved-byte verification with honest lineage."""
import copy
import stat
import sys
import zipfile
from pathlib import Path
from va.common import raw, read, decode, sha, require
from va import receiver
from consumer_runtime.steerdec.pilot_contracts import PilotConfig, PilotState
from va_struct_core import storage, baseline
from . import CONDITION, policy


def seal(data, cut, folder, method):
    folder=Path(folder);services=storage.host_validate(data,cut)
    config=copy.deepcopy(data['configuration']);config.update(num_services=cut['K'],service_ids=[s['id'] for s in services])
    bound,receipt=receiver.invoke(data['descriptor'],folder/'consumer','bind',configuration=config,assignment=cut['assignments'])
    state=bound['snapshot']['input']['original']['parent']
    require(state['assignments']==cut['assignments'],'CONSUMER_CHANGED_MEMBERSHIP')
    p0=dict(project=method['subject'],arm=method['profile'],origin='CPU_STRUCTURAL',k=cut['K'],
        validated_state=state,validated_configuration=config,catalog=services,
        lineage=dict(condition=CONDITION,method_sha256=sha(raw(method)),descriptor_sha256=method['input']['descriptor_sha256'],
            consumption_profile=data['e']['consumption_profile'],assignment_sha256=sha(raw(cut['assignments'])),
            placement_policy=method['placement_policy'],selection_policy=method['selection_policy'],
            actual_selected_K=method['selected_K'],selection_sha256=method['selection_sha256'],
            occurrence_id=method['occurrence_id'],model_starts=0,R2_starts=0))
    p0['record_hash']=sha(raw(p0));h=storage.publish(folder/'P0.jsonl',p0)
    sealed=dict(P0_sha256=h,record_hash=p0['record_hash'],state_id=state['state_id'],assignment_sha256=sha(raw(cut['assignments'])),
        consumer_receipt=receipt,origin='CPU_STRUCTURAL',condition=CONDITION,occurrence_id=method['occurrence_id'],downstream_R2_qualified=False)
    storage.publish(folder/'SEAL.json',sealed)
    return p0,sealed


def authenticate(files, original_consumer=False):
    m=decode(files['METHOD.json']);graph=decode(files['GRAPH_INPUT.json']);bank=decode(files['RAW_BANK.json'])
    require(m['condition']==CONDITION and m['profile'] in policy.PROFILES,'VARIANT_METHOD')
    require(sha(files['RAW_BANK.json'])==m['raw_bank_sha256'] and sha(files['GRAPH_INPUT.json'])==m['graph_input_sha256'],'VARIANT_BANK_BINDING')
    require(sha(files['descriptor.json'])==m['input']['descriptor_sha256'] and sha(files['input-manifest.json'])==m['input']['manifest_sha256'],'VARIANT_INPUT_BINDING')
    descriptor=decode(files['descriptor.json']);require(descriptor['subject_id']==m['subject'] and descriptor['preparation_id']==m['input']['input_id'],'VARIANT_SUBJECT_INPUT')
    require(sha(raw(sorted(graph['nodes'])))==m['input']['population_sha256'] and graph['cap']==m['input']['cap'],'VARIANT_POPULATION')
    require(sha(files['WEIGHTED_GRAPH.json'])==m['weighted_graph_sha256'] and files['WEIGHTED_GRAPH.json']==raw(policy.graph_receipt(graph['nodes'],graph['pairs'])),'TARGET_WEIGHTED_GRAPH')
    view=policy.derive(bank,graph,m['profile'])
    require(view['selection_policy']==m['selection_policy'] and view['placement']==m['placement_policy'],'VARIANT_POLICY_LABEL')
    require(raw(view['selection'])==files['SELECTION.json'] and sha(files['SELECTION.json'])==m['selection_sha256'],'VARIANT_SELECTION')
    require(view['selected']['K']==m['selected_K'] and sha(raw(view['cuts']))==m['effective_cuts_sha256'],'VARIANT_CHOSEN_CUT')
    if view['amendment'] is not None:require(raw(view['amendment'])==files['AMENDMENT.json'],'VARIANT_AMENDMENT')
    rows=[]
    require(m['sealed_K']==list(range(3,13)),'TARGET_ALL_TEN_SEALS_REQUIRED')
    for k in m['sealed_K']:
        cut=next(c for c in view['cuts'] if c['K']==k);prefix=f'candidates/K{k:02d}/'
        p=decode(files[prefix+'P0.jsonl']);s=decode(files[prefix+'SEAL.json']);receipt=decode(files[prefix+'consumer/bind-receipt.json'])
        require(s['P0_sha256']==sha(files[prefix+'P0.jsonl']) and p['record_hash']==sha(raw({a:b for a,b in p.items() if a!='record_hash'}))==s['record_hash'],'VARIANT_P0_HASH')
        require(p['lineage']['method_sha256']==sha(files['METHOD.json']) and p['lineage']['condition']==s['condition']==CONDITION,'VARIANT_CONDITION')
        require(p['lineage']['occurrence_id']==s['occurrence_id']==m['occurrence_id'],'VARIANT_OCCURRENCE')
        require(p['arm']==m['profile'] and p['project']==m['subject'] and p['origin']==s['origin']=='CPU_STRUCTURAL' and p['k']==k,'VARIANT_P0_PROFILE')
        require(p['lineage']['descriptor_sha256']==m['input']['descriptor_sha256'] and p['lineage']['selection_policy']==m['selection_policy'] and p['lineage']['placement_policy']==m['placement_policy'],'VARIANT_P0_POLICY')
        require(p['lineage']['actual_selected_K']==m['selected_K'] and p['lineage']['selection_sha256']==m['selection_sha256'],'VARIANT_P0_SELECTION')
        require(p['validated_state']['assignments']==cut['assignments'] and p['lineage']['assignment_sha256']==s['assignment_sha256']==sha(raw(cut['assignments'])),'VARIANT_ASSIGNMENTS')
        cfg=p['validated_configuration'];require(cfg['num_services']==k and sorted(cfg['entity_ids'])==sorted(graph['nodes']),'VARIANT_CONFIGURATION')
        verified=PilotState.from_candidate(m['input']['input_id'],cut['assignments'],PilotConfig.from_dict(cfg))
        require(verified.state_id==p['validated_state']['state_id']==s['state_id'],'VARIANT_STATE')
        require(receipt==s['consumer_receipt'] and receipt['returncode']==0 and receipt['data_only'] is True and receipt['descriptor_sha256']==m['input']['descriptor_sha256'],'VARIANT_CONSUMER_RETURN')
        expected=[m['interpreter'],'-I','-B',m['input']['consumer']['path'],'bind','--input-dir',str(Path(m['input']['descriptor']).parent),
            '--runtime-root',m['runtime_root'],'--output',str(Path(m['output'])/prefix/'consumer/bind.json'),
            '--configuration',str(Path(m['output'])/prefix/'consumer/configuration.json'),'--assignment',str(Path(m['output'])/prefix/'consumer/assignment.json')]
        require(receipt['command']==expected,'VARIANT_ORIGINAL_RECEIPT_OCCURRENCE')
        if original_consumer:
            body=files[prefix+'consumer/bind.json'];bound=decode(body)
            require(sha(body)==receipt['output_sha256'] and bound['snapshot']['input']['original']['parent']==p['validated_state'] and bound['metric_view']['configuration']==cfg,'VARIANT_BIND_OUTPUT')
            require(decode(files[prefix+'consumer/assignment.json'])==cut['assignments'] and decode(files[prefix+'consumer/configuration.json'])==cfg,'VARIANT_BIND_REQUEST')
        rows.append(dict(K=k,partition_identity=cut['partition_identity'],assignment_sha256=sha(raw(cut['assignments'])),state_id=s['state_id'],P0_sha256=s['P0_sha256'],SEAL_sha256=sha(files[prefix+'SEAL.json']),consumer_output_sha256=receipt['output_sha256']))
    selected=next(r for r in rows if r['K']==m['selected_K'])
    return dict(condition=CONDITION,profile=m['profile'],occurrence_id=m['occurrence_id'],method_sha256=sha(files['METHOD.json']),status='READY',selected=selected,seals=rows,all_ten_cuts_validated=True,original_consumer_bytes_checked=original_consumer,downstream_R2_qualified=False)


def source_files(root, include_bind=True):
    root=Path(root);m=read(root/'METHOD.json')
    names=['WEIGHTED_GRAPH.json','METHOD.json','GRAPH_INPUT.json','RAW_BANK.json','SELECTION.json','descriptor.json','input-manifest.json','components.json']
    if (root/'AMENDMENT.json').is_file():names.append('AMENDMENT.json')
    for k in m['sealed_K']:
        prefix=f'candidates/K{k:02d}/';names.extend(prefix+n for n in ('P0.jsonl','SEAL.json','consumer/bind-receipt.json'))
        if include_bind:names.extend(prefix+'consumer/'+n for n in ('bind.json','configuration.json','assignment.json'))
    return {n:(root/n).read_bytes() for n in names}


def publish_ready(root):
    files=source_files(root);ready=authenticate(files,True);prefix=f'candidates/K{ready["selected"]["K"]:02d}/'
    for name in ('P0.jsonl','SEAL.json'):storage.publish(root/'selected'/name,decode(files[prefix+name]))
    storage.publish(root/'selected/BASELINE_READY.json',ready)
    return ready


def verify_zip(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len({n.casefold() for n in names}),'DUPLICATE_ZIP_NAME')
        for info in z.infolist():baseline.safe_member(info.filename);require(not stat.S_ISLNK(info.external_attr>>16),'ZIP_SYMLINK')
        require(z.testzip() is None,'ZIP_CRC');manifest=decode(z.read('MANIFEST.json'))
        require(set(names)=={'MANIFEST.json'}|{r['path'] for r in manifest['files']} and len(manifest['files'])==len(names)-1,'ZIP_COVERAGE')
        files={r['path']:z.read(r['path']) for r in manifest['files']}
        for r in manifest['files']:require(baseline.identity(files[r['path']])=={k:r[k] for k in ('bytes','sha256')},'ZIP_MEMBER_IDENTITY')
    return files


def write_zip(path, files):
    path.parent.mkdir(parents=True,exist_ok=True)
    manifest=dict(files=[dict(path=n,**baseline.identity(b)) for n,b in sorted(files.items())])
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted({**files,'MANIFEST.json':raw(manifest)}.items()):z.writestr(n,b)
    verify_zip(path)
    return dict(status='VERIFIED',path=str(path.resolve()),**baseline.identity(path.read_bytes()))


def export(root):
    files=source_files(root,False);files['BASELINE_READY.json']=(root/'selected/BASELINE_READY.json').read_bytes()
    receipt=write_zip(root/'delivery/baseline.zip',files)
    portable=verify_capsule(root/'delivery/baseline.zip',receipt['sha256'])
    storage.publish(root/'delivery/BASELINE_VERIFIED.json',dict(receipt,**portable))
    return receipt


def verify_capsule(path,expected):
    require(sha(Path(path).read_bytes())==expected,'EXPECTED_CAPSULE_HASH')
    files=verify_zip(path);ready=authenticate(files,False);record=decode(files['BASELINE_READY.json'])
    require({k:v for k,v in record.items() if k!='original_consumer_bytes_checked'}=={k:v for k,v in ready.items() if k!='original_consumer_bytes_checked'},'CAPSULE_READINESS')
    return dict(coverage='COMPLETE',selected=ready['selected'],original_source_paths_accessed=False,original_consumer_bytes_checked=False,scope='Saved contained policy/bank/map/state and original sealed receipt verification; original bind bytes authenticated at source export.')
