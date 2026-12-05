"""Exact saved selection and prospective fixed-K consumption binding."""
from pathlib import Path
from va.common import ROOT,read,raw,sha,require
from va.budgeted_history import VIEW
from . import CONDITION,ROOT_ID,NAMES

def packet(name):
    require(name in NAMES,'REGISTERED_STRUCTURAL_SUBJECT')
    p=read(ROOT/'core_r2'/(name+'.json'));s=p['selection'];p0=p['P0']
    selection=read(ROOT/'core_r2/SELECTION.json')
    require(s==next(x for x in selection['selections'] if x['subject']==name),'EXACT_PRIMARY_SELECTION')
    require(p['source_archive_sha256']==selection['source_archive_sha256']==sha((ROOT/'core_r2/b6_core5.zip').read_bytes()),'CORE5_PARENT_BINDING')
    require(p0['origin']=='CPU_STRUCTURAL' and p0['project']==name and p0['k']==s['K'],'STRUCTURAL_ORIGIN_AND_K')
    require(sha(raw(p0))==s['P0_sha256'] and p0['record_hash']==s['P0_record_hash']==sha(raw({k:v for k,v in p0.items() if k!='record_hash'})),'EXACT_P0_BYTES')
    require(sha(raw(p0['validated_state']['assignments']))==s['assignment_sha256'],'EXACT_OWNER_BYTES')
    require(len(p0['validated_state']['assignments'])==s['N'],'FULL_TYPE_COUNT')
    return p

def row_cap(k):
    require(type(k) is int and 3<=k<=12,'STRUCTURAL_SUPPORTED_FIXED_K')
    return max(220,41*(k-1))

def run_spec(descriptor,run_id):
    descriptor=Path(descriptor);d=read(descriptor);name=d['subject_id'];p=packet(name);s=p['selection']
    require(run_id==name and sha(descriptor.read_bytes())==s['descriptor_sha256'] and d['preparation_id']==s['input_id'],'STRUCTURAL_DESCRIPTOR_BINDING')
    return dict(version='va-run-spec-v1',run_id=run_id,condition=CONDITION,mode='saved_structural_p0',
        descriptor_sha256=s['descriptor_sha256'],input_id=s['input_id'],subject=name,view=VIEW,
        P0_origin='CPU_STRUCTURAL',P0_sha256=s['P0_sha256'],P0_record_hash=s['P0_record_hash'],
        partition_identity=s['partition_identity'],fixed_k=s['K'],source_archive_sha256=p['source_archive_sha256'],
        model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,k_min=3,k_max=12,
        initializer_starts=0,R2_starts=45,total_starts=45,rounds=15,commits=15,movements=15,focus=6,
        scan_entries=45,native_excluded_sets=10,row_policy='max(220,41*(K-1)) PER_FOCUSED_ASSESSMENT',row_cap=row_cap(s['K']),
        history_policy=VIEW,history_maximum_older_summaries=4,host_history='COMPLETE_RETAINED',
        new_baseline_construction=0,initialization='NOT_SCHEDULED',automatic_promotion=False)

def evidence(descriptor):
    from va.evidence import assemble
    e=assemble(descriptor,view=VIEW);s=packet(read(descriptor)['subject_id'])['selection']
    original=dict(e['constraints']);e['constraints']={**original,'k_min':3,'k_max':12}
    e['consumption_profile']=dict(version='saved-structural-fixed-k-r2-v1',condition=CONDITION,
        descriptor_sha256=s['descriptor_sha256'],fixed_k=s['K'],P0_sha256=s['P0_sha256'],
        source_constraints=original,effective_constraints=e['constraints'],publication_rewritten=False,
        scope='Exact saved structural P0; native downstream qualification required independently')
    require(len(e['components'])==s['N'],'COMPLETE_STRUCTURAL_ATOMS')
    return e

def validate_plan(plan):
    require(plan['task']==CONDITION and plan['batch_id']==ROOT_ID and plan['result_name']=='va_core5_r2_result.zip','STRUCTURAL_CAMPAIGN_IDENTITY')
    require(plan['subject_order']==list(NAMES) and [s['subject'] for s in plan['subjects']]==list(NAMES),'EXACT_FIVE_STRUCTURAL_SUBJECTS')
    require(plan['maximum_project_starts']==225 and plan['maximum_starts_per_subject']==45 and plan['initializer_starts']==0,'STRUCTURAL_CAMPAIGN_BUDGET')
    for s in plan['subjects']:
        path=Path(s['descriptor_member']);require(not path.is_absolute() and '..' not in path.parts,'SAFE_DESCRIPTOR_MEMBER')
        require(run_spec(ROOT/path,s['subject'])==s['run_spec'],'EXACT_SAVED_CHILD_SPEC')
        require(sha((ROOT/s['qualification_member']).read_bytes())==s['qualification_sha256'],'NATIVE_RECEIPT_BINDING')
        q=read(ROOT/s['qualification_member']);require(q['enabled_owner_qualified'] and q['P0_sha256']==s['run_spec']['P0_sha256'],'EXACT_P0_QUALIFICATION')
