"""Weighted episode dispatch adapter; historical contracts/readers stay unchanged."""
import hashlib
from pathlib import Path

from .v3_episode_protocol import load_input as load_original
from .v3_turbomq import canonical_json, fingerprint
from .v3_shadow import FocusRequest
from .v3_focus import focused_operations
from .pilot_v2_protocol import operation_record
from .weighted_representation import WeightedGraph, WeightedContract, require
from .weighted_pilot import confirm, POLICY
from .weighted_assessment_p1 import scan_focus

VERSION = 'steerdec-weighted-paired-focused-episode-v1'
PROJECTS = ('Plants', 'FlowChat', 'AcmeAir')
DECLARATION = {
    'protocol': VERSION, 'objective': 'static-site-weighted-turbomq-development-v1',
    'model': 'qwen2.5:14b', 'ollama': '0.33.3', 'temperature': .2, 'seed': 1730,
    'num_ctx': 32768, 'num_predict': 2048, 'http_wait_seconds': 900,
    'truncate': False, 'shift': False, 'generation_retries': 0, 'warmup_generations': 0,
    'system_prompt_utf8_byte_limit': 65536, 'own_history_limit': 2,
    'project_order': list(PROJECTS), 'focus_count': 6, 'attempts_per_project': 3,
    'commits_per_project': 3, 'component_movements_per_project': 15, 'total_generation_starts': 9,
    'graph_policy': POLICY, 'graph_origin': 'verified_precomputed_control',
    'selector': 'published exact weighted selector: maximum Q_w, fewest components, operation ID',
    'gain_rule': 'every otherwise admissible exact Q_w(child)>Q_w(current), however small',
    'metric_gates': [], 'S_floor': None, 'default_enabled': False,
    'terminal_policy': 'stop entire model schedule on provider/integrity/schema/incomplete/persistence failure',
    'resume_policy': 'close interrupted reservations without dispatch; completed runs read-only',
    'claim': 'three development pairs; shared overlapping diagnostics; no isolated feedback or general efficacy claim',
}


def source_identity():
    root = Path(__file__).parent.parent
    # Old provider, G1, contracts and evaluator implementation remain immutable.
    names = ['steerdec/'+n for n in (
        'search_profile.py', 'weighted_representation.py', 'weighted_pilot.py', 'weighted_episode_protocol.py', 'user_intent.py',
        'weighted_assessment_p1.py', 'performance_p1_freeze.json',
        'weighted_episode_public.py', 'weighted_episode.py', 'weighted_pair_bundle.py',
        'weighted_pair_report.py', 'weighted_pair_export.py', 'weighted_pair_colab.py',
        'v3_episode_protocol.py', 'v3_episode_provider.py', 'v3_focus_provider.py',
        'v3_focus_public.py', 'v3_focus.py', 'v3_shadow.py', 'v3_journal.py', 'v3_contract.py',
        'v3_engine.py', 'v3_turbomq.py', 'pilot_v2_protocol.py', 'pilot_contracts.py',
        'pilot_model_replay_provider.py', 'pilot_ollama.py', 'pilot_integrity.py',
        'pilot_runtime.py', 'pilot_readiness.py', 'colab_runtime.py')]
    names += ['scripts/report_weighted_pair.py', 'docs/weighted-paired-pilot-protocol.md',
              'notebooks/SteerDec_Weighted_Paired_Pilot.ipynb']
    names += [p.relative_to(root).as_posix() for p in sorted((root/'steerdec').glob('postrun_*.py'))]
    return {n: hashlib.sha256((root/n).read_bytes()).hexdigest() for n in names}


def load_input(value):
    from va.receiver import migrate_cold_input
    value, _ = migrate_cold_input(value)
    from .search_profile import require_binding
    require(set(value) in ({'original', 'weighted_graph'},{'original','weighted_graph','search_profile'}), 'weighted_input_fields')
    profile=require_binding(value.get('search_profile'))
    base, p0 = load_original(value['original'], search_profile=value.get('search_profile'))
    data = value['weighted_graph']
    graph = WeightedGraph(base.context.config, base.context.preparation_id,
        tuple((r['a'], r['b'], r['weight']) for r in data['edges']), canonical_json(data))
    return WeightedContract(base, graph, enabled=True, search_profile=profile), p0


def domain(contract, parent, proposal):
    request = FocusRequest.from_context(contract.graph, parent, focus_count=contract.focus_count)
    ops = tuple(focused_operations(request, proposal))
    from .search_profile import table_fields
    lock = {**table_fields(), 'protocol': VERSION, 'parent_state_id': parent.state_id,
            'contract_hash': contract.contract_hash, 'focus': list(proposal.focus_components),
            'operation_ids': [operation_record(op, parent, request.config)['operation_id'] for _, op in ops]}
    return {**lock, 'domain_hash': fingerprint(lock)}


def evaluate(contract, parent, proposal, seen, edits):
    lock = domain(contract, parent, proposal)
    table = scan_focus(contract, parent, proposal, seen_state_ids=seen, edits_used=edits)
    require(lock['operation_ids'] == table['domain_operation_ids'], 'locked_weighted_domain_changed')
    return lock, table


def verify_scan(recorded, expected):
    # Recovery preserves failed assessments; it cannot promote a transient failure.
    from .v3_engine import unavailable_row
    require(len(recorded['candidates']) == len(expected['candidates']), 'scan_coverage_changed')
    for i, row in enumerate(recorded['candidates']):
        error = row.get('evaluation_error')
        if error is not None:
            require(type(error) is str and bool(error), 'invalid_scan_error')
            expected['candidates'][i] = unavailable_row(expected['candidates'][i], error)
            expected['candidates'][i]['independently_verified'] = False
    if any(r.get('evaluation_error') for r in recorded['candidates']):
        expected.update(complete=False, reason='evaluation_error', selected=None)
    expected['candidate_table_hash'] = fingerprint({k:v for k,v in expected.items() if k != 'candidate_table_hash'})
    require(canonical_json(recorded) == canonical_json(expected), 'weighted_scan_does_not_reproduce')


def endpoint(contract, parent, table, lock, revision, edits):
    require(lock['operation_ids'] == table['domain_operation_ids'], 'endpoint_locked_domain_changed')
    child, receipt = confirm(contract, parent, table, edits_used=edits, revision=revision)
    # The reused numerical verifier assigns no scientific LLM credit.
    return child, {'episode_protocol': VERSION, 'domain_hash': lock['domain_hash'],
                   'verification': receipt}
