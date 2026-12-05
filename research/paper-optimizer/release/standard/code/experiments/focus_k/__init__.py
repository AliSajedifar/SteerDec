"""Manifest-driven fixed-focus orchestration over the exact R2 controller."""

STUDY = 'steerdec-manifest-fixed-focus-v1'
ARM_SCHEMA = 'steerdec-manifest-fixed-focus-arm-v1'
ALGORITHM = 'r2-final-reference-fixed-focus-v1'
SOURCE = 'r2-entire-source-appendix-with-fixed-capacity-fallback-v1'
DEFAULT_LIMITS = dict(max_rounds=15, max_model_starts=45, max_focus_scan_entries=45,
                      max_component_movements=15, max_commits_per_round=1)
NOT_AUTHORIZED = 'NOT AUTHORIZED FOR SCIENTIFIC EXECUTION'
