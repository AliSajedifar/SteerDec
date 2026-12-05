"""Reuse scalar-only English heartbeat; no R2 round/scan progress vocabulary."""
from steerdec.study_progress import StudyProgress,duration,NullProgress

class PlannerProgress(StudyProgress):
    def refresh(self,*,force=False):
        with self.lock:
            now=self.clock()
            if not force and now-self.last_refresh<self.interval:return
            self.last_refresh=now;s=self.snapshot
        lines=['STEERDEC | Minimal partition planner | four owner jobs',
            'Phase: '+s.phase+' | '+s.task,
            'Elapsed: '+duration(now-s.invocation_start)+' | Current operation: '+duration(now-s.operation_start),
            'Proposal closure: '+('sealed' if s.science_closed else 'pending')+' | Export: '+s.report_state]
        if s.detail:lines.append(s.detail)
        if s.artifact_path:lines.append('Report: '+s.artifact_path)
        text='\n'.join(lines)
        if self.handle is not None:
            from html import escape
            try:self.handle.update(self.display('<pre>'+escape(text)+'</pre>'));return
            except Exception:self.handle=None
        self.write(text)

def make_progress():
    try:return PlannerProgress()
    except Exception:return NullProgress()
