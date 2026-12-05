"""New occurrence namespace for the selected ordinary R2 science, not a policy."""
from .frozen_six import SixProjectSchedule, ORDER
from .uniform_six import load_bundle as load_uniform
from .vgr_evidence_policy import PROFILE
from .weighted_representation import require
from .v3_journal import _decode

CAMPAIGN='veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1'
RELEASE='steerdec-r2-final-reference-20260925-v1'
INPUT='SteerDec_R2_Final_Reference_Inputs.zip'
NOTEBOOK='SteerDec_R2_Final_Reference.ipynb'
SCHEDULE=SixProjectSchedule(CAMPAIGN,True,270,15,15)


def load_bundle(path,raw,manifest):
    bundle=load_uniform(path,raw,manifest,campaign=CAMPAIGN,release=RELEASE)
    settings=bundle['settings'];features=settings['features']
    require(settings['default_enabled'] is True and settings['input_interface']==PROFILE,'final_reference_active_R2')
    require(features==dict(encode_once_R2_persistence=True,exact_existing_file_reads=True,every_existing_checkpoint_and_fsync=True,
        cross_callback_snapshot_cache=False,detached_committed_boundary_view=True,authenticated_origin_sidecar=True,
        support_contrast=False,R3_active_mask_relaxation=False,R3_incumbent_relative_examples=False,R3_partial_source_fallback=False),
        'final_reference_frozen_features')
    require(settings['seeds']==[1730] and settings['capacity']==dict(byte_limit=131072,input_limit=30720,output_reserve=2048,
        profiles=['mandatory_plus_entire_source_appendix','mandatory_without_source_appendix'],shift=False,truncate=False),'final_reference_capacity')
    # Raw reporting inputs are manifest-bound, never added to decision memory.
    # Their semantic origin joins run only in the detached post-closure reporter.
    for name in ORDER:
        require('evaluation/'+name+'/lexical.json' in raw,'final_reference_origin_input_missing')
    bundle['report_inputs']['NATIVE_CAPABILITY.json']=raw['NATIVE_CAPABILITY.json']
    return bundle
