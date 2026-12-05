"""Invocation-owned exact rendering reuse; no durable or global content cache."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter
from .common import raw, require

REVISION = 'optimizer-exact-preparation-v1'
ACTIVE = ContextVar('optimizer_request_preparation', default=None)

@contextmanager
def scope():
    # Each fit owns its own memo, including nested fits. Nothing survives return.
    memo = dict(values={}, hits=0, preparations=0, seconds=0.0, key_seconds=0.0)
    token = ACTIVE.set(memo)
    try:
        yield memo
    finally:
        ACTIVE.reset(token)

@dataclass(frozen=True)
class Prepared:
    decision: str
    system: str
    output: str
    cards_json: str
    card_section: str
    channel: bool
    card_count: int
    view_json: str
    projection_json: str

def prepare(view, cards):
    from . import channel
    from .request_contract import model_projection
    from steerdec.v3_turbomq import canonical_json
    from steerdec.weighted_episode_public import SYSTEM
    from steerdec.search_profile import system_text
    SYSTEM = system_text(SYSTEM)
    ctx = channel.CURRENT.get()
    memo = ACTIVE.get()
    tick = perf_counter()
    # Exact bytes, not a caller digest/mtime/owner ID, own all invalidation.
    from steerdec.search_profile import binding
    parts = [view, cards, None if ctx is None else {k:v for k,v in ctx.items() if not k.startswith('_')}]
    key = raw(parts if binding() is None else [binding(), *parts])
    if memo is not None:
        memo['key_seconds'] += perf_counter() - tick
        if key in memo['values']:
            memo['hits'] += 1
            return memo['values'][key]
    tick = perf_counter()
    shown, shown_cards = channel.present(view, cards)
    mandatory = {k:v for k,v in shown.items() if k != 'optional_structural_exploration_aids'}
    decision = canonical_json(mandatory)
    if 'optional_structural_exploration_aids' in shown:
        decision = decision[:-1] + ',"optional_structural_exploration_aids":' + canonical_json(shown['optional_structural_exploration_aids']) + '}'
    from . import budgeted_history
    projection = None
    if ctx is not None and ctx['evidence']['version']==budgeted_history.VIEW:
        decision,projection=budgeted_history.render_prepared(shown)
    else:
        decision = channel.decision_text(shown, decision)
    # The projection audit uses the very same presentation, not another present().
    if ctx is not None:
        from . import staged_view, full_tables, budgeted_history
        version = ctx['evidence']['version']
        if version in (staged_view.VIEW, full_tables.VIEW, budgeted_history.VIEW):
            project = staged_view.project if version == staged_view.VIEW else full_tables.project
            if projection is None:projection = project(shown)[1]
            projection['request_contract_projection'] = model_projection(view)[1]
    value = Prepared(decision, channel.focus_system(SYSTEM), channel.focus_language().OUTPUT,
        channel.card_text(shown_cards, canonical_json(shown_cards)),
        '\nBOUNDED_MODEL_CARDS\n' if 'model_channel' in shown else '\nSOURCE_CARD_APPENDIX (canonical_ids index, unchanged excerpt or null)\n',
        'model_channel' in shown, len(shown_cards), canonical_json(shown), canonical_json(projection))
    if memo is not None:
        memo['preparations'] += 1
        memo['seconds'] += perf_counter() - tick
        # At most five selected-history views and an aid view in this fitter.
        require(len(memo['values']) < 16, 'PREPARATION_INVOCATION_BOUND')
        memo['values'][key] = value
    return value

def payload(base, view, cards, index, selection=None):
    from steerdec.v3_turbomq import canonical_json
    p = prepare(view, cards)
    disclosure = (dict(status='DISPLAYED_ENTIRE_ORIGINAL_APPENDIX', card_count=p.card_count) if index == 0 else
        dict(status='NOT_DISPLAYED', reason='Entire source appendix omitted after the full profile failed capacity; unchanged cards remain in bound audit. No retrieval tool is available.'))
    if p.channel:
        disclosure = (dict(status='DISPLAYED_BOUNDED_MODEL_CARDS', card_count=p.card_count) if index == 0 else
            dict(status='NOT_DISPLAYED', reason='Bounded cards omitted after capacity check; retained in audit, no retrieval.'))
    text = p.output + '\nEVIDENCE_FIRST_DECISION\n' + p.decision + '\nSOURCE_APPENDIX_POLICY\n' + canonical_json(disclosure)
    if index == 0:
        text += p.card_section + p.cards_json
    return {**base.payload, 'system':p.system, 'prompt':text, 'format':selection['format'] if selection else base.payload['format']}

def diagnostic_tokens(row):
    """Versioned receipt reader: uncounted rejected trials are not zero tokens."""
    if row.get('native_count_status') == 'NOT_COUNTED_BYTE_NONFIT':
        require(row.get('input_tokens') is None and row.get('fits') is False and row.get('byte_fit') is False,
                'INVALID_UNCOUNTED_NONFIT_RECEIPT')
        return None
    count = row.get('input_tokens')
    require(type(count) is int and count > 0, 'INVALID_MEASURED_RECEIPT')
    return count
