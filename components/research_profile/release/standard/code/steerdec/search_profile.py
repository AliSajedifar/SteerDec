"""Explicit immutable experimental search allowance; absence preserves legacy defaults."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from math import comb

REVISION='steerdec-focus-budget-pilot-v1'
_CURRENT=ContextVar('steerdec_search_profile',default=None)

@dataclass(frozen=True)
class SearchProfile:
    focus_size: int
    budget_profile: str
    def __post_init__(self):
        if type(self.focus_size) is not int or (self.focus_size,self.budget_profile) not in ((6,'B1'),(5,'B2'),(6,'B2'),(7,'B2'),(8,'B2')):
            raise ValueError('UNREGISTERED_SEARCH_PROFILE')
    @property
    def rounds(self):return 15 if self.budget_profile=='B1' else 30
    @property
    def starts(self):return 3*self.rounds
    @property
    def horizon(self):return 10 if self.budget_profile=='B1' else 20
    @property
    def coefficient(self):return sum(comb(self.focus_size,i) for i in (1,2,3))
    def capacity(self,k):return max(220,self.coefficient*(k-1))
    def record(self):return dict(revision=REVISION,focus_size=self.focus_size,budget_profile=self.budget_profile,
        generation_starts=self.starts,fresh_scan_entries=self.starts,rounds=self.rounds,commits=self.rounds,
        TYPE_movement_occurrences=self.rounds,excluded_whole_set_horizon=self.horizon,
        candidate_coefficient=self.coefficient,maximum_operation_arity=3)

def current():return _CURRENT.get()
def binding():return None if current() is None else current().record()
def from_record(record):
    if record is None:return None
    p=SearchProfile(record['focus_size'],record['budget_profile'])
    if p.record()!=record:raise ValueError('SEARCH_PROFILE_RECORD_MISMATCH')
    return p
def require_binding(record):
    p=from_record(record)
    if p!=current():raise ValueError('SEARCH_PROFILE_INVOCATION_MISMATCH')
    return p
@contextmanager
def scope(profile):
    if profile is not None and type(profile) is not SearchProfile:raise TypeError('IMMUTABLE_SEARCH_PROFILE_REQUIRED')
    if current() is not None and current()!=profile:raise ValueError('CROSS_PROFILE_NESTING')
    token=_CURRENT.set(profile)
    try:yield profile
    finally:_CURRENT.reset(token)
def focus_count():return 6 if current() is None else current().focus_size
def movements():return 15 if current() is None else current().rounds
def starts():return 45 if current() is None else current().starts
def horizon():return 10 if current() is None else current().horizon
def capacity(k):return max(220,41*(k-1)) if current() is None else current().capacity(k)
def words(text):
    if current() is None:return text
    return text.replace('six',{5:'five',6:'six',7:'seven',8:'eight'}[focus_count()]).replace('ten excluded whole sets',('ten' if horizon()==10 else 'twenty')+' excluded whole sets')

def manifest_limits(template,k):
    from copy import deepcopy
    m=deepcopy(template);cap=capacity(k)
    m['budgets'].update(candidate_rows=cap,candidate_rows_per_assessment=cap)
    m['effective_profile']['candidate_rows']=cap
    if current() is not None:
        p=current();b=m['budgets'];e=m['effective_profile']
        b.update(focus_components=p.focus_size,commits=p.rounds,movements=p.rounds,rounds=p.rounds,
            scan_entries=p.starts,starts=p.starts,total_commits=p.rounds,total_project_starts=p.starts,total_scan_entries=p.starts)
        e.update(focus_components=p.focus_size,commits_per_arm=p.rounds,component_movements_per_arm=p.rounds,
            native_set_limit=p.horizon,rounds_per_arm=p.rounds,scan_entries_per_arm=p.starts,starts_per_arm=p.starts,
            candidate_rows_rule='max(220,'+str(p.coefficient)+'*(k-1))')
        m['maximum_new_project_starts']=p.starts
    return m

def settings_record(template):
    from copy import deepcopy
    value=deepcopy(template)
    if current() is not None:
        p=current();value['search_profile']=p.record()
        value['limits'].update(commits_per_project=p.rounds,component_movements_per_project=p.rounds,
            native_set_limit=p.horizon,rounds_per_project=p.rounds,scan_entries_per_project=p.starts,
            starts_per_project=p.starts,total_commits=p.rounds,total_scan_entries=p.starts,total_starts=p.starts)
        value['technical_limits']=value['technical_limits'].replace('>10-set','>'+str(p.horizon)+'-set')
    return value
