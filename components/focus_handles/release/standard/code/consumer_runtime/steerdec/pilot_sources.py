"""Stateless bridge from the existing controller to instrumented generation."""
from .pilot_journal import state_from_dict
from .pilot_prompts import build_request
from .pilot_ollama import PilotOllamaClient


class PilotModelSource:
    def __init__(self, context, view, client, condition, *, expected_digest=None, reference=None, treatment_registry=None):
        if type(client) is not PilotOllamaClient or condition not in ('C2', 'C3', 'C4'):
            raise ValueError('Native pilot client and C2/C3/C4 condition required')
        self.context, self.view, self.client, self.condition = context, view, client, condition
        self.treatment_registry = [] if treatment_registry is None else treatment_registry
        self.reference = None
        if condition == 'C4':
            from .pilot_reference import ReferenceArtifact
            if type(reference) is not ReferenceArtifact or not reference.usable:
                raise ValueError('C4 unavailable: informative frozen reference required')
            reference.check_compatible(context.preparation_id, context.config.entity_ids)
            if any(e.startswith('refpair:') for e in view.known_ids):
                raise ValueError('Code and reference evidence IDs must be distinct')
            self.reference = reference
        from .pilot_readiness import usable_digest, IDENTITY_POLICY
        if expected_digest is not None and not usable_digest(expected_digest):
            raise ValueError('Source requires the observed block digest')
        self.expected_digest = expected_digest
        self.identity_binding = {'expected_digest':expected_digest, 'policy':IDENTITY_POLICY}

    def render(self, request, attempt_context):
        parent = None if request['parent'] is None else state_from_dict(
            request['parent'], self.context.config, self.context.preparation_id)
        rendered = build_request(self.context, self.view, self.client.settings,
                             phase=request['kind'], parent=parent, condition=self.condition,
                             slot=request['attempt_index'], private_context=attempt_context.private_context,
                             reference=self.reference)
        self.verify_treatment(rendered, request, attempt_context, parent)
        return rendered

    def verify_treatment(self, rendered, request, attempt_context, parent=None):
        """Construct counterfactual sections locally; never make an extra model call."""
        from .pilot_treatment import verify_rendered, compare_receipts, TreatmentIntegrityError
        if request['kind'] == 'baseline':
            from .pilot_response_contract import verify_baseline_schema
            verify_baseline_schema(rendered.payload['format'], self.context.config, self.context.preparation_id)
        actual = verify_rendered(rendered)
        from .pilot_runtime import fingerprint
        expected_identity = {'condition': self.condition, 'preparation_id': self.context.preparation_id,
            'phase': request['kind'], 'parent_id': None if request['parent'] is None else request['parent']['state_id'],
            'runtime_sha256': fingerprint(self.client.settings.to_dict())}
        if any(actual[key] != value for key, value in expected_identity.items()):
            raise TreatmentIntegrityError('failed_prompt_contract', {'issue': 'source_identity', 'expected': expected_identity, 'actual': actual})
        if request['kind'] == 'baseline':
            from .pilot_baseline import verify_baseline_sections
            from .pilot_prompts import internal_edges
            from .pilot_treatment import read_sections
            verify_baseline_sections(read_sections(rendered.payload['prompt']),
                config=self.context.config, edges=internal_edges(self.context, self.view))
            self.treatment_registry.append(actual)
            return
        if parent is None:
            parent = state_from_dict(request['parent'], self.context.config, self.context.preparation_id)
        # A C2 source never opens a reference or exposes the target in its request.
        conditions = ('C2', 'C3', 'C4') if self.condition == 'C4' else ('C2', 'C3')
        for condition in conditions:
            expected = build_request(self.context, self.view, self.client.settings,
                phase='patch', parent=parent, condition=condition, slot=request['attempt_index'],
                private_context=attempt_context.private_context,
                reference=self.reference if condition == 'C4' else None)
            other = verify_rendered(expected)
            compare_receipts(actual, other)
            if condition == self.condition and actual != other:
                raise TreatmentIntegrityError('failed_prompt_contract', {'actual': actual, 'expected': other})
        for previous in self.treatment_registry:
            compare_receipts(previous, actual)
        self.treatment_registry.append(actual)

    @property
    def known_evidence_ids(self):
        return self.view.known_ids if self.reference is None else self.view.known_ids | self.reference.known_ids

    def reference_review(self, rendered, interpretation, parent, candidate):
        """Audit only: supplied pairs and membership relations, never a teacher score."""
        if self.reference is None:
            return {}
        advice = rendered.preview['reference_advice']
        cited = [] if interpretation is None else interpretation.get('evidence_ids', [])
        relationships = []
        for item in advice['related_entities']:
            a,b = advice['target'],item['entity_id']
            row = {'entities':[a,b], 'evidence_id':item['evidence_id'], 'association':item['association']}
            for name,state in (('parent',parent), ('candidate',candidate)):
                members = {} if state is None else {a.entity_id:a.service_id for a in state.assignments}
                row[name+'_same_service'] = members[a]==members[b] if a in members and b in members else None
            relationships.append(row)
        return {'reference_exposure':advice, 'reference_membership_relationships':relationships,
            'citation_evidence':{eid:{'type':'reference_pair' if eid.startswith('refpair:') else 'code',
                'reference':self.reference.resolve(eid) if eid.startswith('refpair:') else None,
                'actually_supplied':eid in rendered.supplied_evidence_ids, 'claim_support':'not_assessed'} for eid in cited},
            'aggregate_fidelity':None, 'divergence_justification':'not_assessed'}

    def complete(self, rendered, logical_id, record):
        return self.client.complete(rendered, logical_id, record, expected_digest=self.expected_digest)
