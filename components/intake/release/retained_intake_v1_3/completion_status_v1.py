"""Read-only single-baseline terminal validation using frozen Maker digest rules."""
import hashlib,json
from pathlib import Path
VERSION='SOURCE_INTAKE_SEALED_STATUS_V2'

class CompletionError(ValueError):
    def __init__(self,reason,evidence):
        self.evidence=dict(version=VERSION,status='BASELINE_UNSEALED',reason=reason,**evidence)
        super().__init__(reason)

def completion(baseline_out,descriptor,*,run_id="current_monolith",process_returncode=0,subprocess_receipt=None):
    from baseline_maker_v1.common import digest
    root=Path(baseline_out);descriptor=Path(descriptor);evidence=dict(run_id=run_id,process_returncode=process_returncode,subprocess_receipt=subprocess_receipt)
    def read(path):return json.loads(path.read_bytes())
    def need(ok,reason):
        if not ok:raise CompletionError(reason,evidence)
    try:
        d=read(descriptor);key=run_id;folder=root/key
        evidence['descriptor_subject']=d['subject_id']
        need(isinstance(key,str) and key and Path(key).name==key,'INVALID_RUN_ID')
        errors={}
        for label,path in [('terminal',folder/'TERMINAL_STATUS.json'),('barrier',root/'ALL_OUTPUTS_SEALED.json')]:
            try:evidence[label]=read(path)
            except Exception as exc:errors[label]=type(exc).__name__+': '+str(exc)
        evidence['evidence_read_errors']=errors
        # Process failure cannot be overridden by an old, otherwise valid seal.
        need(type(process_returncode) is int and process_returncode==0,'BASELINE_CHILD_NONZERO_EXIT')
        need('terminal' in evidence,'TERMINAL_UNAVAILABLE')
        terminal=evidence['terminal']
        need(terminal.get('status')=='SEALED','BASELINE_TERMINAL_NOT_SEALED')
        need('barrier' in evidence,'BARRIER_UNAVAILABLE')
        barrier=evidence['barrier']
        need(barrier.get('run_count')==1,'SINGLE_REQUESTED_BASELINE_REQUIRED')
        need(barrier.get('status')=='COMPLETE' and barrier.get('final_baselines')==1,'BASELINE_BARRIER_NOT_COMPLETE')
        need(set(barrier.get('terminals',{}))=={key} and barrier['terminals'][key]==terminal,'TERMINAL_BARRIER_MISMATCH')
        seal=read(folder/'FINAL_SEAL.json');evidence['seal_sha256']=digest(seal)
        need(seal.get('status')=='SEALED_BEFORE_EVALUATION','FINAL_SEAL_NOT_VALID')
        need(terminal['seal_sha256']==digest(seal),'TERMINAL_SEAL_HASH_MISMATCH')
        need(set(barrier.get('seals',{}))=={key} and barrier['seals'][key]==seal,'BARRIER_SEAL_MISMATCH')
        names={'baseline_sha256':'BASELINE.json','export_sha256':'BASELINE_EXPORT.json',
            'handoff_sha256':'CONSUMER_HANDOFF.json','source_features_sha256':'SOURCE_FEATURES.json'}
        values={}
        for field,name in names.items():
            values[name]=read(folder/name);need(digest(values[name])==seal[field],'SEALED_OUTPUT_DRIFT:'+name)
        b=values['BASELINE.json'];s=values['SOURCE_FEATURES.json'];h=values['CONSUMER_HANDOFF.json'];x=values['BASELINE_EXPORT.json']
        desc_sha=hashlib.sha256(descriptor.read_bytes()).hexdigest()
        need(b['descriptor_sha256']==s['descriptor_sha256']==desc_sha,'DESCRIPTOR_IDENTITY_MISMATCH')
        need(b['source_preparation_id']==s['input_id']==d['preparation_id'],'SOURCE_INPUT_IDENTITY_MISMATCH')
        need(b['source_binding']==s['source_binding']==h['provenance']['source_binding']==x['source_binding'],'SOURCE_BINDING_MISMATCH')
        need(b['source_features_sha256']==digest(s),'BASELINE_SOURCE_HASH_MISMATCH')
        need(b['N']==s['N']==h['N']==len(s['type_ids']),'SOURCE_UNIVERSE_SIZE_MISMATCH')
        need(b['type_order']==s['type_ids'] and b['type_order_sha256']==digest(b['type_order']),'TYPE_AXIS_MISMATCH')
        need(b['chosen_K']==b['occupied_K']==h['chosen_K']==h['occupied_K'],'OCCUPIED_K_MISMATCH')
        need(b['canonical_partition_hash']==h['canonical_partition_hash']==x['canonical_partition_hash']==seal['canonical_partition_hash'],'PARTITION_IDENTITY_MISMATCH')
        need(b['export_status']==h['validation_status']=='SCHEMA_AND_ASSIGNMENT_VALIDATED','EXPORT_NOT_VALIDATED')
        need(digest(b['canonical_assignment'])==b['canonical_partition_hash'],'CANONICAL_ASSIGNMENT_HASH_MISMATCH')
        services=h['configuration']['service_ids'];owners={r['entity_id']:r['service_id'] for r in h['assignment']}
        need(len(owners)==len(h['assignment'])==b['N'] and set(owners)==set(b['type_order']),'HANDOFF_COVERAGE_MISMATCH')
        need([services.index(owners[t]) for t in b['type_order']]==b['canonical_assignment'],'HANDOFF_OWNER_MISMATCH')
        return dict(version=VERSION,status='BASELINE_SEALED_SUCCESS',single_baseline=True,
            baseline_generated_in_this_check=False,seal_sha256=digest(seal),descriptor_sha256=desc_sha,
            baseline_sha256=digest(b),source_features_sha256=digest(s),subject=d['subject_id'],run_id=key,process_returncode=process_returncode,subprocess_receipt=subprocess_receipt,N=s['N'],K=b['chosen_K'])
    except CompletionError:raise
    except Exception as exc:raise CompletionError(type(exc).__name__+': '+str(exc),evidence) from exc
