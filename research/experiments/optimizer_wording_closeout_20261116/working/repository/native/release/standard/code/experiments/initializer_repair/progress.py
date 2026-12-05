"""English scalar monitor for the sealed four-project sequence."""
from dataclasses import replace
from steerdec.study_progress import StudyProgress,NullProgress
class SilentProgress(NullProgress):
    def configure(self,*args,**kwargs):pass
def make_progress():
    try:
        p=StudyProgress();p.snapshot=replace(p.snapshot,study='Four projects | shared A, BASE_V1 / KEEP_FIXED / FLEX_FIXED | AcmeAir R2-UF6 only');return p
    except Exception:return SilentProgress()
