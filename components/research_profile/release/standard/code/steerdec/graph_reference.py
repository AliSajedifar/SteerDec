"""One unscored current-parent reference; no scan, provider, or archive access."""
from dataclasses import dataclass
import json
from pathlib import Path
from time import perf_counter

from . import llm_focus_interface as v11
from . import weighted_pilot
from .weighted_episode import own_history
from .weighted_episode_public import envelope
from .medium_capacity import MediumPayload, CapacityError, input_budget, POLICY
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import require
from .search_profile import focus_count

VERSION = 'steerdec-llm-graph-reference-v1'
CAMPAIGN = 'llm-graph-reference-v1-six-project-development-seed1730'
ORDER = ('Plants', 'FlowChat', 'AcmeAir', 'JPetStore', 'PetClinic-SpringFramework', 'DayTrader')
LABEL = '\nREFERENCE_FOCUS\n'
NOTE = ('An optional reference_focus is computed from the current parent by a deterministic crossing-weight seed and weighted-connectivity expansion. '
        'It is unscored: it does not establish positive gain, admissibility, or optimality. '
        'Select exactly six components or abstain using the unchanged output schema. '
        'You may keep, modify, or ignore the reference using the full current evidence and your own verified episode feedback. '
        'No agreement, disagreement, or explanation is required.')


def reference(graph, parent):
    proposal, trace = weighted_pilot.weighted_focus(graph, parent)
    return {'kind': 'unscored_graph_reference', 'parent_state_id': parent.state_id,
            'policy_id': trace['policy'], 'focus': list(proposal.focus_components),
            'candidate_scores_available': False}, trace


@dataclass(frozen=True)
class Payload:
    base: object
    reference_json: str
    trace_json: str
    construction_seconds: float
    accounting: object = None

    @property
    def payload(self):
        old = self.base.payload
        return {**old, 'system': old['system'] + '\n' + NOTE,
                'prompt': old['prompt'] + LABEL + self.reference_json}

    def verify(self, model):
        result = self.base.verify(model)
        ref, trace, public = map(json.loads, (self.reference_json, self.trace_json, self.base.public_json))
        require(set(ref) == {'kind', 'parent_state_id', 'policy_id', 'focus', 'candidate_scores_available'}
                and ref['kind'] == 'unscored_graph_reference' and ref['candidate_scores_available'] is False
                and ref['parent_state_id'] == trace['parent_state_id'] == public['parent_state_id']
                and trace['weighted_context_id'] == public['context_id'] and ref['policy_id'] == trace['policy']
                and ref['focus'] == sorted({s['chosen'] for s in trace['steps']}) and len(ref['focus']) == focus_count()
                and set(ref['focus']) <= {public['canonical_ids'][c[0]] for c in public['components']},
                'current_parent_reference_binding')
        result.update(payload_sha256=fingerprint(self.payload),
            input_envelope={**envelope(self.payload, self.base.envelope_policy), 'interface': VERSION},
            reference_focus=ref, reference_construction_trace=trace)
        if self.accounting is not None:
            facts, _ = self.accounting.measure(self.payload)
            input_budget(facts['input_tokens'])
            result['matched_token_accounting'] = facts
        return result

    def reconcile(self, provider):
        return MediumPayload.reconcile(self, provider)

    @property
    def identity(self):
        return self.accounting.identity


def render(public, info, *, policy=None, accounting=None):
    try:
        old = v11.render(public, own_history(info), v11.feedback(info), policy=policy)
        start = perf_counter()
        ref, trace = reference(info['contract'].graph, info['state'])
        seconds = perf_counter() - start
        result = Payload(old, canonical_json(ref), canonical_json(trace), seconds, accounting)
        result.verify('qwen2.5:14b')
        return result
    except ValueError as exc:
        if 'weighted_system_prompt_exceeds_' in str(exc):
            raise CapacityError('INPUT_ENVELOPE_INCOMPATIBLE', reason=str(exc),
                                byte_limit=131072 if policy else 65536) from exc
        raise


class Profile:
    def __init__(self, project, accounting):
        require(project in ORDER, 'fixed_reference_schedule')
        self.project, self.accounting = project, accounting
        self.policy = POLICY if project == 'DayTrader' else None
        self.view_seconds = self.reference_seconds = 0.
        self.reference_constructions = 0

    def verify(self):
        require(type(self) is Profile and self.accounting.verified, 'native_accounting_required')

    @property
    def declaration(self):
        return {**v11.DECLARATION, 'input_interface': VERSION, 'campaign_id': CAMPAIGN,
                'project_order': [self.project], 'total_generation_starts': 3,
                'system_prompt_utf8_byte_limit': 131072 if self.policy else 65536,
                'envelope_policy': self.policy, 'graph_origin': 'authenticated_archived_baseline_only',
                'claim': 'Exposed development input hypothesis; no demonstrated improvement.'}

    @property
    def identity(self):
        import hashlib
        return {'input_interface': VERSION, 'campaign_id': CAMPAIGN, 'project': self.project,
                'envelope_policy': self.policy, 'tokenizer_identity': self.accounting.identity,
                'renderer_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

    def render_attempt(self, public, info):
        start = perf_counter()
        try:
            result = render(public, info, policy=self.policy, accounting=self.accounting)
            self.reference_seconds += result.construction_seconds
            self.reference_constructions += 1
            return result
        finally:
            self.view_seconds += perf_counter() - start


def agreement(reference_focus, final):
    if final is None or not final:
        return {'reference_equal': None, 'overlap_count': None, 'additions': None, 'removals': None}
    ref, chosen = set(reference_focus), set(final)
    return {'reference_equal': ref == chosen, 'overlap_count': len(ref & chosen),
            'additions': sorted(chosen-ref), 'removals': sorted(ref-chosen)}
