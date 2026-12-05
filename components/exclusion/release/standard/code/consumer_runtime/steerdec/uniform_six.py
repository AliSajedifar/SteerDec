"""Explicit uniform-P0 cohort binding; unchanged six-project scientific limits."""
from .frozen_six import SixProjectSchedule, ORDER, load_bundle as load_frozen
from .v3_fqn_initialization import initialize, VERSION
from .pilot_contracts import PilotConfig
from .pilot_proposals import state_dict
from .v3_journal import _decode
from .v3_turbomq import fingerprint
from .weighted_representation import require
from .vgr_evidence_policy import PROFILE

CAMPAIGN='steerdec-six-uniform-fqn-p0-seed1730-r2'
RELEASE='steerdec-recovery-feedback-r2-uniform-p0-v1'
SCHEDULE=SixProjectSchedule(CAMPAIGN,True,270,15,15)


def load_bundle(path,raw,manifest, *, campaign=CAMPAIGN, release=RELEASE):
    bundle=load_frozen(path,raw,manifest,campaign=campaign,release=release)
    maps=_decode(raw['initialization/P0_MAPS.json'])
    require(maps['campaign']==campaign and maps['initializer']==VERSION,'uniform_initializer_identity')
    require(bundle['settings']['input_interface']==PROFILE,'uniform_default_aid_profile')
    require(set(maps['projects'])==set(ORDER),'uniform_mapping_roster')
    roster=bundle['roster']['projects']
    require(len(roster)==6 and {r['project'] for r in roster}==set(ORDER),'uniform_roster')
    for name,snapshot in bundle['snapshots'].items():
        original=snapshot['input']['original'];row=maps['projects'][name]
        require(snapshot['start']['fresh_campaign']==campaign,'uniform_cold_campaign')
        config=PilotConfig.from_dict(original['context']['configuration'])
        p0,provenance=initialize(config,original['context']['preparation_id'])
        require(original['parent']==row['state']==state_dict(p0),'uniform_canonical_P0')
        require(row['provenance']==provenance and row['assignment_identity']==fingerprint(row['state']['assignments']),
                'uniform_score_blind_provenance')
        source=original['source_provenance']
        require(source['campaign']==campaign and source['initializer']==VERSION and
                source['assignment_identity']==row['assignment_identity'] and
                source['source_preparation_id']==p0.preparation_id,'uniform_source_binding')
        r=next(r for r in roster if r['project']==name)
        require(r['state_id']==p0.state_id and r['Q']==snapshot['start']['parent_Q'] and
                r['inherited_movements']==r['inherited_starts']==0 and r['remaining_movements']==15 and
                r['initializer']==VERSION and r['scheduled'] is True,'uniform_roster_binding')
        require(bundle['metric_views'][name]['initializer']==VERSION and
                bundle['metric_views'][name]['initialization_binding']==source,'uniform_metric_provenance')
    bundle['report_inputs'].update({n:b for n,b in raw.items() if n.startswith('initialization/')})
    return bundle
