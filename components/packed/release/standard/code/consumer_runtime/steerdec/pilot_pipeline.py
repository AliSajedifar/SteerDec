"""Small prepared-input entrypoint; no legacy preparation or client imports."""

from copy import deepcopy

from .pilot_controller import REAL_MODE, run_pilot


def validated_snapshot(prepared):
    """Detach and validate frozen preparation without rebuilding or weakening freshness."""
    from .preparation import BundleError, PreparedProject, StalePreparationError, _environment, _implementation, _validate

    if type(prepared) is not PreparedProject:
        raise TypeError("run_prepared_pilot requires an existing PreparedProject")
    snapshot = PreparedProject(deepcopy(prepared.metadata), prepared.vectors.copy(), prepared.idf.copy())
    snapshot.vectors.setflags(write=False)
    snapshot.idf.setflags(write=False)
    _validate(snapshot)
    if snapshot.metadata["implementation"] != _implementation() or snapshot.metadata["environment"] != _environment():
        raise StalePreparationError("Prepared input implementation/dependency fingerprints changed")
    if not snapshot.ready or snapshot.config is None:
        raise BundleError("Prepared input is not ready; inspect its existing evidence diagnostics")
    return snapshot


def run_prepared_pilot(prepared, **controller_options):
    if any(key in controller_options for key in ("preparation_id", "config", "known_evidence_ids", "metric_context")):
        raise TypeError("Prepared identity, configuration and evidence IDs cannot be overridden")
    snapshot = validated_snapshot(prepared)
    if controller_options.get("execution_mode") == REAL_MODE:
        from .pilot_metrics import MetricContext
        controller_options["metric_context"] = MetricContext.from_prepared(snapshot)
    return run_pilot(snapshot.preparation_id, snapshot.config,
                     known_evidence_ids=tuple(item["evidence_id"] for item in snapshot.metadata["text"]["evidence"]),
                     **controller_options)
