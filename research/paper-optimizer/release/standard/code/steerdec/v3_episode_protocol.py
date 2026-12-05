"""Separately versioned development episode. Exact D and G1 remain unchanged."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json

from .v3_turbomq import canonical_json, fingerprint, verify_endpoint
from .v3_contract import V3Contract, context_from_record
from .v3_journal import implementation_record
from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .pilot_v2_protocol import operation_record, operation_from_dict, materialize
from .v3_shadow import FocusRequest
from .v3_focus import focused_operations
from .v3_focus_public import make_public, render, PublicContext, MODEL, MODEL_INPUT_BYTE_CAP
from .v3_engine import evaluate_candidates, select_best, SELECTOR, unavailable_row

VERSION = 'steerdec-v3-focused-episode-development-v1'
INTERFACE = VERSION + '-own-history-2'
PROJECTS = ('Plants', 'FlowChat')
DECLARATION = {
    'protocol': VERSION, 'interface': INTERFACE, 'project_order': list(PROJECTS),
    'attempts_per_project': 3, 'commits_per_project': 3, 'total_generation_starts': 6,
    'component_movements_per_project': 15, 'focus_count': 6, 'own_history_limit': 2,
    'domain': 'complete focused G1; all existing destinations; full graph effects',
    'selector': SELECTOR, 'progress': 'exact strictly positive fixed-K TurboMQ D',
    'terminal_policy': 'stop entire episode on malformed, provider/integrity failure or incomplete scoring',
    'resume_policy': 'reconstruct confirmed prefix; close unfinished episode without any new dispatch',
    'repeat_policy': 'same focus and same parent consumes slot without rescore; different parent allowed',
    'no_progress_scope': 'this focus only; no global optimum claim',
    'model': MODEL, 'ollama': '0.33.3', 'num_ctx': 32768, 'num_predict': 2048,
    'temperature': 0.2, 'seed': 1730, 'truncate': False, 'shift': False,
    'http_timeout_seconds': 900, 'generation_retries': 0, 'warmup_generations': 0,
    'claim': 'development integration only; no E0 approval, LLM superiority or isolated feedback effect',
}


def source_identity():
    root = Path(__file__).parent
    names = ('v3_episode_protocol.py', 'v3_episode_provider.py', 'v3_episode.py',
             'v3_episode_bundle.py', 'v3_episode_colab.py', 'v3_episode_artifacts.py',
             'v3_focus.py', 'v3_shadow.py', 'v3_focus_public.py', 'v3_focus_provider.py',
             'pilot_model_replay_provider.py', 'pilot_ollama.py', 'pilot_integrity.py',
             'pilot_readiness.py', 'v3_focus_artifacts.py', 'colab_runtime.py')
    return {n: hashlib.sha256((root/n).read_text(encoding='utf-8').encode()).hexdigest() for n in names}


def load_input(value, *, search_profile=None):
    from .search_profile import require_binding
    profile = require_binding(search_profile) if search_profile is not None else None
    edit_budget = 15 if profile is None else profile.rounds
    context = context_from_record(value['context'])
    contract = V3Contract.from_dict(context, value['contract'])
    parent = state_from_dict(value['parent'], context.config, context.preparation_id)
    if (not contract.exact or contract.edit_budget != edit_budget or
            value['source_implementation'] != implementation_record(contract) or
            value['edits_used'] != 0 or set(value['seen_state_ids']) != {parent.state_id} or
            not contract.hard_valid(parent) or not contract.guard(parent)):
        raise ValueError('Invalid frozen exact-D P0 input or source binding')
    if contract.progress_order(parent) != verify_endpoint(context, parent):
        raise ValueError('P0 independent measurement mismatch')
    return contract, parent


def public_current(contract, parent, edits, cards):
    return make_public(FocusRequest.from_context(contract.context, parent, focus_count=6),
        minimum=contract.guard_min_service_size, maximum=contract.guard_max_service_size,
        edits_used=edits, edit_budget=15, source_cards=cards)


@dataclass(frozen=True)
class EpisodePayload:
    public_json: str
    history_json: str
    payload_json: str

    @property
    def payload(self): return json.loads(self.payload_json)

    def verify(self, model):
        expected = render_episode(PublicContext(self.public_json), json.loads(self.history_json))
        if model != MODEL or expected != self:
            raise ValueError('Episode request/model mutation')
        return {'payload_sha256': fingerprint(self.payload),
                'public_context_sha256': PublicContext(self.public_json).identity}


def render_episode(public, history):
    if type(history) is not list or len(history) > 2:
        raise ValueError('Only two own prior attempts allowed')
    # The controller supplies this closed projection, never raw provider text or labels.
    for row in history:
        if set(row) != {'attempt', 'parent_state_id', 'focus', 'outcome', 'committed_operation', 'exact_gain'}:
            raise ValueError('Unregistered own-history field')
    payload = render(public).payload
    old = 'This is an exploratory development diagnostic; no architecture is committed.'
    if old not in payload['system']: raise ValueError('Frozen base interface changed')
    payload['system'] = payload['system'].replace(old,
        'This is a development focused episode. Only the deterministic controller may commit '
        'a fully verified positive endpoint. Own history describes this episode only; '
        'a no-improvement outcome is scoped to its proposed focus.')
    payload['prompt'] += '\nEPISODE INTERFACE\n' + INTERFACE + '\nOWN HISTORY\n' + canonical_json(history) + '\n'
    if len((payload['system'] + payload['prompt']).encode()) > MODEL_INPUT_BYTE_CAP:
        raise ValueError('Episode input exceeds frozen byte cap; no truncation')
    return EpisodePayload(public.serialized, canonical_json(history), canonical_json(payload))


def domain(contract, parent, proposal):
    request = FocusRequest.from_context(contract.context, parent, focus_count=6)
    ops = tuple(focused_operations(request, proposal))
    lock = {'protocol': VERSION, 'scope': 'focused_g1', 'parent_state_id': parent.state_id,
            'focus': list(proposal.focus_components), 'selector': SELECTOR,
            'members': [{'kind': kind, 'operation_id': operation_record(op, parent, contract.context.config)['operation_id']}
                        for kind, op in ops]}
    return ops, {**lock, 'domain_hash': fingerprint(lock)}


def evaluate(contract, parent, proposal, seen, edits):
    ops, lock = domain(contract, parent, proposal)
    table = evaluate_candidates(contract, parent, candidate_operations=ops,
                                seen_state_ids=seen, edits_used=edits)
    # Independent complete-assignment check for every numerically assessed child.
    for (_, op), row in zip(ops, table['candidates']):
        if row['hard_valid']:
            child = materialize(op, parent, contract.context.config).candidate
            if verify_endpoint(contract.context, child) != row['q']:
                raise ValueError('Independent candidate measurement mismatch')
    return lock, table


def verify_scan(recorded, expected):
    # Preserve unavailable observations; recovery never promotes a failed scan.
    if len(recorded.get('candidates', [])) != len(expected['candidates']):
        raise ValueError('Focused candidate coverage mismatch')
    failed = False
    for i, row in enumerate(recorded['candidates']):
        error = row.get('evaluation_error')
        if error is not None:
            if type(error) is not str or not error.isidentifier(): raise ValueError('Invalid metric failure')
            expected['candidates'][i] = unavailable_row(expected['candidates'][i], error)
            failed = True
    if failed:
        expected.update(complete=False, reason='evaluation_error', selected=None)
        expected['candidate_table_hash'] = fingerprint({k:v for k,v in expected.items() if k != 'candidate_table_hash'})
    if canonical_json(recorded) != canonical_json(expected):
        raise ValueError('Focused scan, scope, completeness or selector does not reproduce')


def endpoint(contract, parent, table, lock, revision, edits):
    row = table['selected']
    if (table['scope'] != 'focus' or not table['complete'] or not table['domain_exhausted'] or
            row is None or row != select_best(table['candidates']) or
            table['parent_state_id'] != parent.state_id or lock['parent_state_id'] != parent.state_id or
            table['edits_used'] != edits or not 1 <= revision <= 3):
        raise ValueError('No complete selected focused endpoint')
    op = operation_from_dict(row['operation'], contract.context.config, parent, 'G1')
    result = materialize(op, parent, contract.context.config)
    child = result.candidate
    if (not result.valid or not contract.hard_valid(child) or not contract.guard(child) or
            child.state_id != row['child_state_id'] or child.state_id in table['seen_state_ids'] or
            edits + row['moved_components'] > 15):
        raise ValueError('Endpoint constraints, identity, cycle or budget failure')
    before, after = verify_endpoint(contract.context, parent), verify_endpoint(contract.context, child)
    if (before != table['parent_q'] or after != row['q'] or after-before != row['gain'] or
            not contract.improves(after, before)):
        raise ValueError('Independent selected endpoint/gain failure')
    record = {'protocol': VERSION, 'scope': 'focused_g1', 'domain_hash': lock['domain_hash'],
              'table_hash': table['candidate_table_hash'], 'selector': SELECTOR, 'revision': revision,
              'parent_state_id': parent.state_id, 'child': state_dict(child),
              'operation': row['operation'], 'operation_id': row['operation_id'],
              'parent_q': before, 'q': after, 'gain': after-before,
              'edit_count': edits+row['moved_components'], 'independent_complete_assignment_verified': True}
    return record, child
