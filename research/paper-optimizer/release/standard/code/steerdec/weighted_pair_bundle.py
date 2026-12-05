"""Exact three-P0 inputs; detached model inputs and separately bound controls/views."""
import hashlib
import json
from pathlib import Path
import re
import zipfile

from .v3_turbomq import canonical_json, fingerprint
from .v3_journal import _decode
from .pilot_proposals import state_dict
from .weighted_representation import ClosedCallSites, build_graph, require
from .weighted_pilot import weighted_focus
from . import weighted_episode_protocol as protocol
from .weighted_episode_public import public_current, prospective_bound

INPUT_FILENAME = 'SteerDec_Weighted_Paired_Pilot_Inputs_v1.zip'
ORIGINAL_AUDIT_SHA = '6930477db42dd9c34d9387a3fa90b1c535fcb5a3cb5ceaae35d713b7f8ab9dda'
# Populated from the verified complete 605536a8 evidence, never from pilot outcomes.
FROZEN = {'Plants/input.json': '1a20de53d406177eb4a3d5837261851062b20521f5d9fe2c45663f09b60a5e1e', 'Plants/graph.json': '8b0c94557213daf2f7508b9e075c6b0773b8364057a84ac381f790f4b238f2a4', 'Plants/control.json': '2cec763b3d25d96ee91e8de70ff393f188384fc9fe31cee5ec86caf74c7c6f16', 'Plants/lexical.json': 'c4710c24ff6e4dae9d50bf0e8268781828d58eaea96fa4991978c2e8d58dfa00', 'FlowChat/input.json': '56924accc4ae265e5ed8dc67a4ac4bf0aa8a42e669a8a607854abdbf2bfa1a04', 'FlowChat/graph.json': 'a4abd53bb9f291eb3ad9dc5d11976d075a5837b781be4f937646fa3a6a72426d', 'FlowChat/control.json': '91516c8c6b2687a3c01956cede7e8d55e5ba0badf440744fb6c64b1fb70e7716', 'FlowChat/lexical.json': 'e0fd4094bb386f1adddb8434bb8ee2201a3953700a631a00bbb13104aecfceb7', 'AcmeAir/input.json': '53fb7ae52b7fc1e31157252703b54dbf0c7a90e00aa1b46acfb3bbcd2216e4fe', 'AcmeAir/graph.json': 'e14c2f88ad632034b6b88e2d05ae662134513a473b551d4c56970b842468999f', 'AcmeAir/control.json': '7d54a3d2b57f47cb7d2f7b3d426382267ada64ddb91b586eab60e8d8c2c27e0e', 'AcmeAir/lexical.json': 'f32926bc9cc2f2d4781347ae23cbcf6276c35696d1324c55d7ea48c8dc7f320c', 'legacy_bindings.json': 'eb15249db58e2601bfd2dc857e38a79c40a57a91c8e0b641c4ebb5aa05ea5bf5'}


def sha(raw): return hashlib.sha256(raw).hexdigest()


def adapter_identity():
    # Only these adapters extend the old numerical/control treatment. The input's
    # full source binding separately authenticates the notebook/provider/exporter.
    names=('weighted_episode_protocol.py','weighted_pilot.py','weighted_representation.py')
    return {n:sha(Path(__file__).with_name(n).read_bytes()) for n in names}


def verify_archive(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        expected={'bundle.json','legacy_bindings.json','control_parity.json','MANIFEST.json'} | {
            p+'/'+n+'.json' for p in protocol.PROJECTS for n in ('input','graph','lexical','control')}
        require(set(names)==expected and len(names)==len(expected),'weighted_input_exact_members')
        require(sum(i.file_size for i in archive.infolist())<64*1024**2 and archive.testzip() is None,'weighted_input_size_crc')
        require(all(not i.is_dir() and (i.external_attr>>16)&0o170000 != 0o120000 for i in archive.infolist()),'weighted_input_regular_members')
        manifest=_decode(archive.read('MANIFEST.json'))
        require(set(manifest)=={'protocol','files'} and manifest['protocol']==protocol.VERSION and
                set(manifest['files'])==expected-{'MANIFEST.json'},'weighted_input_manifest')
        payload={n:archive.read(n) for n in expected-{'MANIFEST.json'}}
        for n,raw in payload.items():require(manifest['files'][n]=={'bytes':len(raw),'sha256':sha(raw)},'weighted_input_hash:'+n)
        return payload


def metadata(published_sha):
    require(re.fullmatch('[0-9a-f]{40}',published_sha) is not None,'exact_published_sha_required')
    return {'protocol':protocol.VERSION,'published_sha':published_sha,'source_identity':protocol.source_identity(),
            'declaration':protocol.DECLARATION,'frozen_files':FROZEN,'original_weighted_audit_sha256':ORIGINAL_AUDIT_SHA}


def load_bundle(path, published_sha):
    payload=verify_archive(path)
    require(_decode(payload['bundle.json'])==metadata(published_sha),'weighted_bundle_source_profile_publication')
    for name,expected in FROZEN.items():require(sha(payload[name])==expected,'frozen_dependency_changed:'+name)
    inputs={};controls={};views={};bounds={}
    for name in protocol.PROJECTS:
        value={'original':_decode(payload[name+'/input.json']),'weighted_graph':_decode(payload[name+'/graph.json'])}
        c,p0=protocol.load_input(value)
        rebuilt=build_graph(c.base.context,ClosedCallSites(payload[name+'/lexical.json'].decode()))
        require(rebuilt.to_dict()==c.graph.to_dict(),'frozen_weighted_source_graph_changed')
        inputs[name]=value;controls[name]=_decode(payload[name+'/control.json']);views[name]=payload[name+'/lexical.json'].decode()
        require(controls[name]['states'][0]['state']==state_dict(p0) and controls[name]['closed'],'control_original_P0_or_closed')
        bounds[name]=prospective_bound(public_current(c,p0,0,value['original']['source_cards']))
        require(bounds[name]['within_envelope'],'prospective_weighted_prompt_overflow:'+name)
    parity=_decode(payload['control_parity.json'])
    require(parity['status']=='PASS' and parity['adapter_identity']==adapter_identity() and
            parity['frozen_files']==FROZEN and parity['projects']==list(protocol.PROJECTS), 'unverified_precomputed_control_adapter')
    return {'model_inputs':inputs,'controls':controls,'views':views,'legacy_bindings':_decode(payload['legacy_bindings.json']),
            'control_parity':parity,'readiness':bounds,
            'binding':{'protocol':protocol.VERSION,'published_sha':published_sha,'input_zip_sha256':sha(Path(path).read_bytes()),
                       'metadata_sha256':fingerprint(metadata(published_sha)),'original_weighted_audit_sha256':ORIGINAL_AUDIT_SHA}}


def verify_precomputed(inputs, controls):
    """ONE offline adapter replay of the supplied control; never called by Colab."""
    receipts=[]
    for name in protocol.PROJECTS:
        c,current=protocol.load_input(inputs[name]);seen={current.state_id};edits=0;revision=0
        trace=controls[name];count=0
        for attempt in trace['attempts']:
            require(attempt['parent_state_id']==current.state_id,'control_own_parent_mismatch')
            proposal,proof=weighted_focus(c.graph,current)
            require(proof==attempt['focus_proof'],'control_weighted_focus_changed')
            lock,table=protocol.evaluate(c,current,proposal,seen,edits)
            require(canonical_json(table)==canonical_json(attempt['table']),'control_focused_selection_parity')
            count+=len(table['candidates'])
            if table['selected'] is not None:
                child,receipt=protocol.endpoint(c,current,table,lock,revision+1,edits)
                require(attempt['child']==state_dict(child) and receipt['verification']==attempt['commit'],'control_endpoint_parity')
                current=child;seen.add(current.state_id);edits=receipt['verification']['edit_count'];revision+=1
            require(attempt['retained_state_id']==current.state_id,'control_retention_changed')
        require(trace['last_confirmed_state_id']==current.state_id and trace['component_movements']==edits and trace['commits']==revision,'control_final_changed')
        receipts.append({'project':name,'actual_candidate_rows_verified':count,'last_confirmed_state_id':current.state_id,
                         'commits':revision,'movements':edits,'control_origin':'verified_precomputed_control'})
    return {'status':'PASS','projects':list(protocol.PROJECTS),'receipts':receipts,
        'source_identity_at_verification':protocol.source_identity(),'adapter_identity':adapter_identity(),
        'frozen_files':FROZEN,'offline_adapter_replays_per_project':1,
        'graph_generation_calls':0,'new_scientific_replicates':0}


def build_bundle(payload, target, published_sha, parity):
    require(set(payload)==set(FROZEN),'prepared_frozen_payload_members')
    for n,raw in payload.items():require(sha(raw)==FROZEN[n],'prepared_source_hash:'+n)
    payload={**payload,'bundle.json':canonical_json(metadata(published_sha)).encode(),
             'control_parity.json':canonical_json(parity).encode()}
    manifest={'protocol':protocol.VERSION,'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in payload.items()}}
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for n,raw in payload.items():archive.writestr(n,raw)
        archive.writestr('MANIFEST.json',canonical_json(manifest))
    return load_bundle(target,published_sha)
