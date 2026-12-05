"""Existing scalar-only English monitor, plus blueprint/allocation phase labels."""
from dataclasses import replace
from steerdec.study_progress import StudyProgress,NullProgress

class SilentProgress(NullProgress):
    def configure(self,*args,**kwargs):pass

def make_progress():
    try:
        progress=StudyProgress()
        progress.snapshot=replace(progress.snapshot,study='Catalog -> Map bounded revision | frozen A, FLEX then KEEP_ONLY; independent valid R2 roles')
        return progress
    except Exception:return SilentProgress()
