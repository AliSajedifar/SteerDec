"""English progress for four one-policy planner attempts."""
from dataclasses import replace
from steerdec.study_progress import StudyProgress,NullProgress
class SilentProgress(NullProgress):
    def configure(self,*args,**kwargs):pass
def make_progress():
    try:
        p=StudyProgress();p.snapshot=replace(p.snapshot,study='Four projects | hypotheses, draft, review, final, optional repair | planner only, 20 starts maximum');return p
    except Exception:return SilentProgress()
