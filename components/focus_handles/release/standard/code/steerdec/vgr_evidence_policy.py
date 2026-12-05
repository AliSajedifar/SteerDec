"""Two fixed continuation schedules; historical defaults remain replayable."""
from dataclasses import dataclass

BUGFIX_PROFILE = 'steerdec-evidence-chronology-bugfix-v2'
PROFILE = 'veriarch-coverage-directed-evidence-v2'
HANDLE_PROFILE = 'steerdec-coverage-directed-evidence-focus-handles-v1'
CAMPAIGN = 'steerdec-vgr-evidence-first-two-parent-seed1730'
INPUT_NAME = 'SteerDec_Evidence_First_Inputs.zip'
NOTEBOOK_NAME = 'SteerDec_Evidence_First.ipynb'
WIREFIX_CAMPAIGN = 'steerdec-vgr-evidence-first-wirefix-two-parent-seed1730'
WIREFIX_INPUT = 'SteerDec_Evidence_First_Wirefix_Inputs.zip'
WIREFIX_NOTEBOOK = 'SteerDec_Evidence_First_Wirefix.ipynb'
ACMEAIR_CAMPAIGN = 'steerdec-evidence-first-acmeair-followthrough-seed1730'
ACMEAIR_INPUT = 'SteerDec_AcmeAir_Followthrough_Inputs.zip'
ACMEAIR_NOTEBOOK = 'SteerDec_AcmeAir_Followthrough.ipynb'
LAST_MOVEMENT_CAMPAIGN = 'steerdec-evidence-first-acmeair-last-movement-seed1730'
LAST_MOVEMENT_INPUT = 'SteerDec_AcmeAir_Last_Movement_Inputs.zip'
LAST_MOVEMENT_NOTEBOOK = 'SteerDec_AcmeAir_Last_Movement.ipynb'


@dataclass(frozen=True)
class Schedule:
    campaign: str
    evidence_first: bool = False
    total_starts: int = 6
    rounds: int = 2
    commits: int = 2

    @property
    def total_commits(self):
        return 1 if self.campaign == LAST_MOVEMENT_CAMPAIGN else 2

    def order(self, registered):
        return [n for n in ('DayTrader','AcmeAir') if n in registered] if self.evidence_first else registered

    def stages(self, project):
        return ('draft', 'refinement_1') if self.evidence_first and project == 'DayTrader' else ('draft', 'refinement_1', 'refinement_2')

    def starts(self, project):
        return len(self.stages(project)) if self.evidence_first else 6

    def limits(self, project):
        return dict(rounds=self.rounds, stages=list(self.stages(project)), starts=self.starts(project),
                    scan_entries=self.starts(project), commits=self.commits,
                    total_starts=self.total_starts, total_scan_entries=self.total_starts,
                    total_commits=2, lifetime_movements=15, native_set_limit=10,
                    R2_condition='Preceding R1 supplied a fresh, complete, healthy assessment.')


EVIDENCE = Schedule(CAMPAIGN, True, 5, 1, 1)
WIREFIX = Schedule(WIREFIX_CAMPAIGN, True, 5, 1, 1)


class AcmeAirFollowthrough(Schedule):
    """A new fixed allowance at the committed child; existing policy unchanged."""
    def order(self, registered):
        return ['AcmeAir'] if 'AcmeAir' in registered else []

    def starts(self, project):
        return 6 if project == 'AcmeAir' else 0


ACMEAIR = AcmeAirFollowthrough(ACMEAIR_CAMPAIGN, True, 6, 2, 2)


class AcmeAirLastMovement(AcmeAirFollowthrough):
    """One final round within the existing cumulative movement ceiling."""
    def starts(self, project):
        return 3 if project == 'AcmeAir' else 0

    def limits(self, project):
        return {**super().limits(project), 'total_commits':1}


LAST_MOVEMENT = AcmeAirLastMovement(LAST_MOVEMENT_CAMPAIGN, True, 3, 1, 1)


def schedule(bundle):
    campaign = bundle['settings'].get('campaign_id', bundle['binding'].get('campaign'))
    if campaign == 'veriarch-six-uniform-fqn-p0-seed1730-r2-final-v1':
        from .final_reference import SCHEDULE
        return SCHEDULE
    if campaign == 'steerdec-six-uniform-fqn-p0-seed1730-r2':
        from .uniform_six import SCHEDULE
        return SCHEDULE
    if campaign == 'steerdec-frozen-six-project-from-p0-seed1730-r1':
        from .frozen_six import SCHEDULE
        return SCHEDULE
    if campaign == LAST_MOVEMENT_CAMPAIGN:
        return LAST_MOVEMENT
    if campaign == ACMEAIR_CAMPAIGN:
        return ACMEAIR
    if campaign == WIREFIX_CAMPAIGN:
        return WIREFIX
    if campaign == CAMPAIGN:
        return EVIDENCE
    return Schedule('steerdec-history-row-view-v1-daytrader-post-context-memory-seed1730')
