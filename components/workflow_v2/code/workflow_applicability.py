"""The registered native focus is independent of Maker and fixed partition K."""
from global_k54.common import read, require


def focus(release, configuration):
    from steerdec.pilot_contracts import PilotConfig
    required = read(release/'metadata/R2_TEMPLATE.json')['effective_profile']['focus_components']
    require(required == 6, 'REGISTERED_FOCUS_SIZE')
    return len(PilotConfig.from_dict(configuration).components), required


def native_exit_code(answer):
    """Command adapters print the structured outcome before returning this status."""
    return 2 if answer.get('status') == 'NATIVE_NOT_APPLICABLE' else 0
