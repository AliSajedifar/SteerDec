"""Real T5/T6 adapters for the existing T4 seams. Generation remains scripted."""
from .pilot_controller import AttemptContext, EvidenceAssessment, GateAssessment, REAL_MODE
from .pilot_metrics import MetricContext, MetricEvidenceError, assess_patch, measure
from .search import scan_neighborhood


class PilotEvaluation:
    def __init__(self, context, *, scan_options=None):
        if type(context) is not MetricContext:
            raise TypeError('Real evaluation requires a validated MetricContext')
        self.context = context
        self.scan_options = dict(scan_options or {})
        if set(self.scan_options) - {'max_operations', 'max_seconds', 'clock'}:
            raise ValueError('Unknown scan option')

    def baseline(self, candidate):
        try:
            metrics = measure(self.context, candidate)
            return EvidenceAssessment(metrics.available, 'assessable' if metrics.available else 'no_within_service_pairs',
                                      {'evaluation': REAL_MODE, 'metrics': metrics.to_dict()})
        except MetricEvidenceError as exc:
            return EvidenceAssessment(False, exc.code, {'error': str(exc)})

    def prepare(self, parent, p0):
        scan = scan_neighborhood(self.context, parent, p0, **self.scan_options)
        stop = None
        if not scan.available:
            stop = 'evidence_failure'
        elif not scan.complete:
            stop = 'infrastructure_failure'
        elif scan.target is None:
            stop = 'neighborhood_exhausted'
        return AttemptContext(private_context={'evaluation': REAL_MODE, 'scan': scan.to_dict()},
                              stop_category=stop, reason=scan.reason)

    def evaluate(self, parent, candidate, p0, attempt_context, patch):
        scan = attempt_context.private_context.get('scan', {})
        if (scan.get('context_id'), scan.get('parent_id'), scan.get('p0_id')) != (
                self.context.context_id, parent.state_id, p0.state_id) or not scan.get('complete') or not scan.get('available'):
            return GateAssessment(False, 'evaluation_context_mismatch', False)
        decision = assess_patch(self.context, parent, candidate, p0, scan.get('target'), patch)
        return GateAssessment(decision.accepted, decision.reason, decision.available, decision.details)
