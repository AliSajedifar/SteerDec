"""Isolated F6/H10 transfer profiles, preserving the existing 1X profiles."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from copy import deepcopy

REVISION = 'FQN_TRANSFER_ARITY_1X_V1'
BUDGET_2X = 'F6_BUDGET_2X_H10_V1'
_CURRENT = ContextVar('steerdec_transfer_arity_profile', default=None)

@dataclass(frozen=True)
class SearchProfile:
    max_transfer_arity: int
    budget_profile: str | None = None
    def __post_init__(self):
        if self.budget_profile not in (None, BUDGET_2X):
            raise ValueError('UNREGISTERED_BUDGET_PROFILE')
        permitted = (4, 5) if self.budget_profile is None else (4, 5, 6)
        if type(self.max_transfer_arity) is not int or self.max_transfer_arity not in permitted:
            raise ValueError('UNREGISTERED_TRANSFER_ARITY')
    @property
    def rounds(self): return 15 if self.budget_profile is None else 30
    @property
    def starts(self): return 45 if self.budget_profile is None else 90
    @property
    def focus_size(self): return 6
    @property
    def horizon(self): return 10
    @property
    def coefficient(self): return {4: 56, 5: 62, 6: 63}[self.max_transfer_arity]
    def capacity(self, k): return max(220, self.coefficient * (k - 1))
    def record(self):
        value = dict(revision=REVISION, max_transfer_arity=self.max_transfer_arity,
            neighborhood_revision=REVISION, focus_size=6, generation_starts=self.starts,
            fresh_scan_entries=self.starts, rounds=self.rounds, commits=self.rounds,
            TYPE_movement_occurrences=self.rounds, excluded_whole_set_horizon=10,
            candidate_coefficient=self.coefficient)
        if self.budget_profile is not None:
            value.update(revision=f'FQN_TRANSFER_T{self.max_transfer_arity}_2X_H10_V1',
                budget_profile=BUDGET_2X,
                neighborhood_revision='FQN_TRANSFER_ARITY_THROUGH_6_V1')
        return value

def current(): return _CURRENT.get()
def binding(): return None if current() is None else current().record()
def from_record(record):
    if record is None: return None
    p = SearchProfile(record['max_transfer_arity'], record.get('budget_profile'))
    if p.record() != record: raise ValueError('SEARCH_PROFILE_RECORD_MISMATCH')
    return p
def require_binding(record):
    p = from_record(record)
    if p != current(): raise ValueError('SEARCH_PROFILE_INVOCATION_MISMATCH')
    return p
@contextmanager
def scope(profile):
    if profile is not None and type(profile) is not SearchProfile:
        raise TypeError('IMMUTABLE_SEARCH_PROFILE_REQUIRED')
    if current() is not None and current() != profile:
        raise ValueError('CROSS_PROFILE_NESTING')
    token = _CURRENT.set(profile)
    try: yield profile
    finally: _CURRENT.reset(token)

def movements(): return 15 if current() is None else current().rounds
def starts(): return 45 if current() is None else current().starts
def focus_count(): return 6
def max_transfer_arity(): return 3 if current() is None else current().max_transfer_arity
def group_sizes(): return range(2, max_transfer_arity() + 1)
def families(): return ('move', 'exchange', *('group_move_' + str(n) for n in group_sizes()))
def capacity(k): return max(220, {3: 41, 4: 56, 5: 62, 6: 63}[max_transfer_arity()] * (k - 1))
def table_fields(): return {} if current() is None else {'search_profile': binding()}
def require_contract(contract):
    return require_binding(None if contract.search_profile is None else contract.search_profile.record())

def manifest_limits(template, k):
    m = deepcopy(template); cap = capacity(k)
    m['budgets'].update(candidate_rows=cap, candidate_rows_per_assessment=cap)
    m['effective_profile']['candidate_rows'] = cap
    if current() is not None:
        m['effective_profile']['candidate_rows_rule'] = f'max(220,{current().coefficient}*(k-1))'
        if current().budget_profile is not None:
            m['budgets'].update(commits=30, movements=30, rounds=30, scan_entries=90,
                starts=90, total_commits=30, total_project_starts=90, total_scan_entries=90)
            m['effective_profile'].update(commits_per_arm=30, component_movements_per_arm=30,
                rounds_per_arm=30, scan_entries_per_arm=90, starts_per_arm=90)
            m['maximum_new_project_starts'] = 90
    return m

def settings_record(template):
    value = deepcopy(template)
    if current() is not None:
        value['search_profile'] = binding()
        if current().budget_profile is not None:
            value['limits'].update(commits_per_project=30, component_movements_per_project=30,
                rounds_per_project=30, scan_entries_per_project=90, starts_per_project=90,
                total_commits=30, total_scan_entries=90, total_starts=90)
    return value

def system_text(original):
    if current() is None: return original
    old = 'GroupMove-2/3 domain'
    if original.count(old) != 1: raise ValueError('ARITY_SYSTEM_STATEMENT_BINDING')
    return original.replace(old, 'GroupMove-' + '/'.join(map(str, group_sizes())) + ' domain')
