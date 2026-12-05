"""Input-only v1.1 adapter. No candidate generation, scorer, files or provider access."""
from dataclasses import dataclass
import json
from pathlib import Path
from time import perf_counter

from . import weighted_episode_public as original
from .weighted_episode_protocol import DECLARATION as BASE
from .weighted_representation import require
from .v3_turbomq import canonical_json, fingerprint

VERSION = 'veriarch-llm-focus-interface-v1.1'
CAMPAIGN = 'llm-focus-interface-v1.1-development-seed1730'
DECLARATION = {**BASE, 'input_interface': VERSION, 'default_enabled': True,
    'campaign_id': CAMPAIGN, 'claim': 'Nine exposed development attempts; no isolated feedback causality or general superiority claim.'}
SYSTEM = original.SYSTEM + (
    ' Focus IDs are possible operation operands, not representative business classes, service labels, '
    'or a proposed single service. They need not all share a service. Moves may target any existing '
    'engine-allowed service; exchanges and group moves use unchanged atomic G1 rules. A failed '
    'single move does not rule out a group. Coupling, names and source text prove neither legality '
    'nor positive gain. Respect remaining movement budget; no significance threshold or gain larger '
    'than the preceding gain is required. Do not repeat an identical certified exhausted focus in '
    'its unchanged effective context. This concerns the jointly scanned focus, not blame or bans '
    'on its members or a global optimum. A new parent needs renewed reasoning and may reuse the '
    'same support. Return only the existing abstain/focus schema.')
GATES = ('hard_valid', 'guard', 'within_budget', 'no_cycle', 'progress')


def structural_aid(public):
    services = public['services']; si = {s:i for i,s in enumerate(services)}
    components = sorted(public['components'], key=lambda row: row[0])
    values = {c:[0, [0]*len(services)] for c, _, _ in components}
    component_of, owners = {}, {}
    require(len(values) == len(components), 'duplicate_component')
    for c, members, service in components:
        require(bool(members) and service in si, 'component_members_owner')
        for e in members:
            require(e not in component_of, 'overlapping_components')
            component_of[e], owners[e] = c, service
    for a, b, weight in public['weighted_edges']:
        require(type(weight) is int and weight > 0 and a != b, 'positive_nonself_edge')
        x,y = component_of[a], component_of[b]
        if x == y: values[x][0] += weight
        else:
            values[x][1][si[owners[b]]] += weight
            values[y][1][si[owners[a]]] += weight
    return {'version': VERSION, 'service_order': services,
        'columns': ['component_id_index','label','owner_service_index','member_count',
                    'within_component_weight','boundary_weight_by_service'],
        'rows': [[c, str(c)+':'+public['canonical_ids'][c].rsplit('.',1)[-1], si[s], len(m),
                  values[c][0], values[c][1]] for c,m,s in components],
        'meaning': 'Index-qualified labels are unique display aids; canonical IDs and original members are authoritative. '
                   'Within-component undirected edges count once. Boundary entries connect OTHER components in each '
                   'service, including owner service. Observed coupling is not delta-Q or movability.'}


def scan_counts(table):
    if table is None: return None
    rows = table['candidates']
    known = lambda r,g: None if r.get('evaluation_error') else r.get(g)
    return {'generated_rows': table['domain_size'], 'evaluated_rows': len(rows),
        'error_rows': sum(bool(r.get('evaluation_error')) for r in rows),
        'hard_valid_rows': sum(known(r,'hard_valid') is True for r in rows),
        'all_non_progress_gates_rows': sum(all(known(r,g) is True for g in GATES[:-1]) for r in rows),
        'positive_admissible_rows': sum(all(known(r,g) is True for g in GATES) for r in rows),
        'gate_failure_counts_nonexclusive': {g:sum(known(r,g) is False for r in rows) for g in GATES},
        'gate_unknown_counts': {g:sum(known(r,g) is None for r in rows) for g in GATES}}


def matching_negative(table, info, focus):
    if not table or not table.get('complete') or not table.get('domain_exhausted'): return False
    rows = table['candidates']; contract = info['contract']
    return (len(rows) == table['domain_size'] and not any(r.get('evaluation_error') for r in rows)
        and table['selected'] is None and not any(r.get('admissible') is True for r in rows)
        and table['weighted_context_id'] == contract.graph.context_id
        and table['contract_hash'] == contract.contract_hash
        and table['objective_version'] == contract.to_dict()['objective_version']
        and table['parent_state_id'] == info['state'].state_id
        and table['edits_used'] == info['edits']
        and table['seen_state_ids'] == sorted({s.state_id for s in info['states']})
        and sorted(table['focus']) == sorted(focus or []))


def feedback(info):
    """Only reconstructed durable attempts from the current project episode enter here."""
    earlier = [a for a in info['attempts'] if a.get('outcome')]
    by_slot = {a['reservation']['slot']:a for a in earlier}
    rows = []
    for a in earlier[-2:]:
        ref = a.get('cache_of_slot'); source = by_slot.get(ref) if ref else a
        table = source.get('table') if source else None
        committed = a['outcome'] == 'committed'
        verification = a['endpoint']['verification'] if committed else {}
        rows.append({'source_attempt':a['reservation']['project_attempt'], 'source_slot':a['reservation']['slot'],
            'outcome':a['outcome'], 'prior_parent_relation':'same' if a['reservation']['parent_state_id'] == info['state'].state_id else 'different',
            'focus':a.get('focus'), 'full_error_free_scan':table['complete'] if table else None,
            'scan_reference_slot':ref or (a['reservation']['slot'] if table else None),
            'new_evaluated_rows':0 if ref or table is None else len(table['candidates']),
            'recorded_scan_counts':scan_counts(table),
            'committed_operation':verification.get('operation'),
            'committed_exact_gain':str(verification['gain_Q_w']) if committed else None,
            'certified_exhausted_in_current_context':matching_negative(table, info, a.get('focus'))})
    return {'version':VERSION, 'attempts':rows,
        'scope':'Earlier durable own-episode results only. Referenced counts belong to the original scan; '
                'a repeat has zero new evaluations. Gate failures overlap; uncomputed gates are unknown. '
                'Negative evidence concerns the joint focused domain, never individual members or the whole project.'}


@dataclass(frozen=True)
class Payload:
    public_json: str
    history_json: str
    feedback_json: str
    payload_json: str
    envelope_policy: str | None = None

    @property
    def payload(self): return json.loads(self.payload_json)

    def verify(self, model):
        require(type(self) is Payload and model == BASE['model'] and self == render(
            self.public_json, json.loads(self.history_json), json.loads(self.feedback_json), policy=self.envelope_policy), 'focus_v11_payload_mutation')
        return {'payload_sha256':fingerprint(self.payload), 'public_context_sha256':fingerprint(json.loads(self.public_json)),
                'input_envelope':{**original.envelope(self.payload, self.envelope_policy), 'interface':VERSION}}


def render(public_json, history, verified_feedback, *, policy=None):
    old = original.render(public_json, history, policy=policy)  # validates unchanged public/history schema
    require(verified_feedback['version'] == VERSION and len(verified_feedback['attempts']) <= 2, 'own_feedback_version')
    aid = structural_aid(json.loads(public_json)); payload = old.payload
    prefix, suffix = payload['prompt'].split('\nOUTPUT:', 1)
    payload.update(system=SYSTEM, prompt=prefix+'\nCURRENT STRUCTURAL AID\n'+canonical_json(aid)+
        '\nCONTROLLER FEEDBACK\n'+canonical_json(verified_feedback)+'\nOUTPUT:'+suffix)
    original.envelope(payload, policy)
    return Payload(public_json, old.history_json, canonical_json(verified_feedback), canonical_json(payload),policy)


class Profile:
    """Small renderer extension; timing includes journal reconstruction renders explicitly."""
    def __init__(self): self.view_seconds = 0.; self.view_constructions = 0
    def verify(self): require(type(self) is Profile, 'focus_v11_profile')
    @property
    def declaration(self): return DECLARATION
    @property
    def identity(self):
        import hashlib
        return {'input_interface':VERSION, 'campaign_id':CAMPAIGN,
                'renderer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    def render_attempt(self, public_json, info):
        from .weighted_episode import own_history
        start = perf_counter()
        try: return render(public_json, own_history(info), feedback(info))
        finally:
            self.view_seconds += perf_counter()-start; self.view_constructions += 1


def prospective_bound(public_json):
    """Conservative length arithmetic, never a fabricated dispatchable request."""
    bound = original.prospective_bound(public_json); d=json.loads(public_json)
    aid = structural_aid(d); width=len(str(max(1,d['total_weight'])))
    # Each boundary entry and within weight can be at most total graph weight.
    for row in aid['rows']:
        row[2]=len(d['services']); row[4]=int('9'*width); row[5]=[int('9'*width)]*len(d['services'])
    empty={'version':VERSION,'attempts':[], 'scope':feedback({'attempts':[]})['scope']}
    # Each record contains six IDs + one operation/gain, gate counters bounded by scan limit.
    # Exact longest metadata shell; variable ID/operation/gain strings are bounded
    # independently by the existing outcome formula (which also adds 300 bytes).
    count=int('9'*len(str(d['limits']['scan_limit'])))
    counters={'generated_rows':count,'evaluated_rows':count,'error_rows':count,'hard_valid_rows':count,
        'all_non_progress_gates_rows':count,'positive_admissible_rows':count,
        'gate_failure_counts_nonexclusive':dict.fromkeys(GATES,count),'gate_unknown_counts':dict.fromkeys(GATES,count)}
    shell={'source_attempt':3,'source_slot':9,'outcome':'repeated_focus_same_parent',
        'prior_parent_relation':'different','focus':[], 'full_error_free_scan':False,
        'scan_reference_slot':9,'new_evaluated_rows':count,'recorded_scan_counts':counters,
        'committed_operation':None,'committed_exact_gain':None,'certified_exhausted_in_current_context':False}
    per=bound['derivation']['per_outcome_bytes_bound']+len(canonical_json(shell).encode())
    extra=len(SYSTEM[len(original.SYSTEM):].encode())
    extra+=len(canonical_json(aid).encode())+len(canonical_json(empty).encode())+2*per+64
    size=bound['conservative_future_bytes']+extra
    return {**bound, 'conservative_future_bytes':size, 'headroom_utf8_bytes':original.BYTE_CAP-size,
        'within_envelope':size<=original.BYTE_CAP, 'v11_additional_bytes_bound':extra,
        'p0_bytes':original.envelope(render(public_json,[],empty).payload)['system_prompt_utf8_bytes']}
