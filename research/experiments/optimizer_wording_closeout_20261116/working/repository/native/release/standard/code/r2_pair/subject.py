"""One-subject schedule wiring and durable export-only entry; no new science."""
from .common import require,read
from steerdec.search_profile import require_binding
from steerdec.frozen_six import SixProjectSchedule
from steerdec import final_reference

class DescriptorSchedule(SixProjectSchedule):
    @property
    def total_commits(self): return self.commits
    def order(self,registered):
        require(list(registered)==self.selected_projects,'EXACT_DESCRIPTOR_SUBJECT_ORDER')
        return self.selected_projects
    def limits(self,project):
        require(project in self.selected_projects,'DESCRIPTOR_PROJECT_REQUIRED')
        return {**super().limits(project),'total_commits':self.commits,
            **(dict(lifetime_movements=self.search_profile.rounds,native_set_limit=self.search_profile.horizon) if getattr(self,'search_profile',None) else {})}
    def starts(self,project):return self.total_starts

def install_schedule(manifest):
    profile=require_binding(manifest.get('search_profile'))
    starts=45 if profile is None else profile.starts;rounds=15 if profile is None else profile.rounds
    authority=manifest['r2_execution_authority'];projects=[r['project'] for r in manifest['arms']]
    require(manifest.get('maintenance_stage_only') is False and authority['scope']=='STEERDEC-FRESH-B-INTEGRATION-1'
        and authority['run_id']==manifest['campaign'] and authority['input_id']==manifest['descriptor_input_id'],
        'EXPLICIT_DESCRIPTOR_RUN_AUTHORITY')
    require(projects==manifest['project_order'] and len(projects)==1 and manifest['maximum_new_project_starts']==starts,'ONE_FRESH_ARM_ALLOWANCE')
    # Only routing/aggregate metadata change. Inherited stage eligibility,
    # per-project ceilings and all scanner/controller functions stay unchanged.
    schedule=DescriptorSchedule(final_reference.CAMPAIGN,True,starts,rounds,rounds)
    object.__setattr__(schedule,'selected_projects',projects)
    object.__setattr__(schedule,'search_profile',profile)
    final_reference.SCHEDULE=schedule

def export_only(manifest,root,source):
    from .loader import load_arm
    from .report import export
    from .observational import saved_timings
    from .export_guard import install_export_guard
    require(read(root/'PAIR.json')==manifest,'TM_EXACT_EXISTING_CAMPAIGN_REQUIRED')
    bundles={};receipts={}
    for row in manifest['arms']:
        bundles[row['arm_id']],receipts[row['arm_id']]=load_arm(manifest,row,source)
    require(all((root/'arms'/r['arm_id']/'campaign.jsonl').is_file() for r in manifest['arms']),
        'TM_EXPORT_REQUIRES_EXISTING_JOURNAL')
    provenance=dict(mode='PERSISTENT_EXPORT_ONLY',forbidden_entries=[],target_inference=0,
        raw_journals_read_only=True,additional_scans=0)
    # Report caches/publication live outside arms. The original journal/table
    # tree and all extracted source are persistently immutable in this process.
    from steerdec.v3_journal import writer_lock
    with writer_lock(root/'outer.lock'):
        install_export_guard(root/'arms',source,provenance)
        return export(manifest,root,bundles,receipts,None,
            saved_timings(root)+[dict(scope='export_only_guard',provenance=provenance)],source=source)
