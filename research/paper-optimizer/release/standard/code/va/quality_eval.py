"""Detached post-seal archived-reference comparison. Never imported by prompts."""
from .common import read,sha,require,ROOT
from .external_eval import measure

def comparison_closure():
    from pathlib import Path
    return {n:sha((Path(__file__).parent/n).read_bytes()) for n in ('quality_eval.py','joint_audit.py')}

def compare(ledger,subject,study=None):
    binding=subject['archived_reference'];path=ROOT/binding['member']
    require(sha(path.read_bytes())==binding['sha256'],'ARCHIVED_REFERENCE_BYTES')
    ref=read(path)
    require(ref['descriptor_sha256']==ledger['descriptor_sha256'],'ARCHIVED_REFERENCE_DESCRIPTOR')
    # A failed initializer delivers no new P0. Retain the archived original,
    # without fabricating a paired result or loading evidence for selection.
    ledger['reference_provenance']=ref
    if ledger.get('evidence') is None:return ledger
    require(len(ledger['rows'])==1 and ledger['rows'][0]['evaluation_status']=='EXECUTED','PILOT_COMPARISON_AFTER_SEAL')
    state=ref['state'];r=measure(ledger['evidence'],state['assignments'],state_id=state['state_id'],condition=ref['condition'],parent=ref['parent_sha256'])
    require(r['binding']['evidence_id']==ledger['rows'][0]['binding']['evidence_id'],'EXACT_PAIRED_EVIDENCE')
    ledger['archived_reference']=dict(label='Archived selected P0 (detached reference)',evaluation_status='EXECUTED',**r)
    ledger['comparison_policy']='Predesignated original P0; exact same full-B population/evidence and unchanged shared seven kernels. No metrics fed to model, no combined vote or K selector.'
    ledger['comparison_code_sha256']=sha(__import__('pathlib').Path(__file__).read_bytes())
    ledger['comparison_closure']=comparison_closure()
    if subject['run_spec']['condition']=='VA-LEGACY5-JOINT-BASELINE-1':
        from .external_eval import COLS
        from .joint_audit import observe
        new=ledger['rows'][0];ledger['signed_deltas']={}
        for col in COLS:
            a,b=new['metrics'][col],r['metrics'][col]
            require(a.get('metric_id')==b.get('metric_id'),'PAIRED_METRIC_IDENTITY')
            valid=a['status']=='VALUE' and b['status']=='VALUE' and type(a.get('value')) in (int,float) and type(b.get('value')) in (int,float)
            ledger['signed_deltas'][col]=dict(value=a['value']-b['value'] if valid else None,operation='new_P0 minus archived_P0',
                new_status=a['status'],reference_status=b['status'],new_reason=a.get('reason_code'),reference_reason=b.get('reason_code'),metric_id=a.get('metric_id'))
        ledger['boundary_observations']=observe(study,ledger)
    return ledger
