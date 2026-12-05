"""Opt-in capability summary before K; unchanged behavior evidence and owners."""
import copy
import sys
from types import SimpleNamespace

from .binding import raw, sha, require
from . import behavior39 as behavior, kfirst35 as base, role_aligned36 as aligned

PROFILE = 'B6_Q25_K_EVIDENCE_FIRST_V1'
OLD_INSTRUCTION = ('First choose k, then describe exactly k distinct implemented responsibilities. '
                   'Choose granularity from the provided implementation and collaboration evidence.')
NEW_INSTRUCTION = ('First use boundary_basis to list, as short semicolon-separated names, the implemented capability families '
                   'supported by the supplied declarations and collaborations. Then choose k to group those families '
                   'into service-level responsibilities and describe exactly k roles. One family need not equal one service.')
prepare = behavior.prepare


def catalog_schema(admitted):
    shape = copy.deepcopy(base.catalog_schema(admitted))
    for alternative in shape['oneOf']:
        count, basis, roles = alternative['allOf']
        alternative['allOf'] = [basis, count, roles]
    return shape


def catalog_request(view, seed=1730):
    original = behavior.catalog_request(view, seed)
    prefix, body = original['prompt'].rsplit('\n', 1)
    old_order = 'Emit fields in this exact order: k, boundary_basis, services.'
    require(prefix.count(OLD_INSTRUCTION) == prefix.count(old_order) == 1, 'EVIDENCE_FIRST_PREFIX_DRIFT')
    prefix = prefix.replace(OLD_INSTRUCTION, NEW_INSTRUCTION).replace(
        old_order, 'Emit fields in this exact order: boundary_basis, k, services.')
    return dict(original, prompt=prefix + '\n' + body, format=catalog_schema(base.grounded.handles(view)))


class Request(behavior.Request):
    """Inherit the exact reversible overflow and actual context/output budget."""


def decode_catalog(value, e, req, received, cell):
    require(type(value) is dict and list(value) == ['boundary_basis', 'k', 'services'], 'EVIDENCE_FIRST_FIELDS_ORDER')
    require(cell['profile'] == PROFILE, 'EVIDENCE_FIRST_PROFILE')
    # Only the validation view is re-keyed; request and literal return stay intact.
    validation = {key: value[key] for key in ('k', 'boundary_basis', 'services')}
    cat, support = behavior.decode_catalog(validation, e, req, received, dict(cell, profile=behavior.PROFILE))
    support.update(profile=PROFILE, cell=cell, schema='B6_EVIDENCE_FIRST_CATALOG_SUPPORT_V1')
    return cat, support


def catalog_records(support):
    records = behavior.catalog_records(support)
    for record in records.values():
        record['profile'] = PROFILE
    records['CATALOG_PLAN.json']['schema'] = 'B6_EVIDENCE_FIRST_PLAN_V1'
    return records


def authenticate_catalog(store, e, view, cell, accounting, native, required=False):
    if not store.exists('CATALOG_SUPPORT.json'):
        require(not required, 'SAVED_CATALOG_SUPPORT_MISSING')
        return
    from .practical30 import authenticated_return
    req = Request(catalog_request(view, cell['seed']), 'catalog', accounting, native, cell['seed'])
    received = authenticated_return(store, 'calls/000', req, None, e, cell)
    require(native.accepts(req.grammar, received['content']), 'SAVED_CATALOG_NATIVE')
    cat, support = decode_catalog(base.parse(received['content']), e, req, received, cell)
    require(store.get('CATALOG_SUPPORT.json') == support, 'SAVED_CATALOG_SUPPORT_CHANGED')
    for name, value in catalog_records(support).items():
        require(store.get(name) == value, 'SAVED_CATALOG_PLAN_CHANGED')
    require(store.get('CATALOG.json') == dict(catalog=cat, source_id=received['source_id'],
            raw_sha256=sha(received['content'].encode())), 'SAVED_CATALOG_PROJECTION_CHANGED')


def responsibility_signature(catalog):
    """Nonsemantic cost guard: names, citations and list order do not count."""
    rows = catalog['catalog']
    return (len(rows), sorted(' '.join(row['responsibility'].split()) for row in rows))


def __getattr__(name):
    return getattr(behavior, name)


policy = SimpleNamespace(io=sys.modules[__name__], ev=SimpleNamespace(catalog_request=catalog_request,
    check_page=aligned.check_page, fitted=aligned.fitted, union=behavior.evidence.union),
    checked_final=behavior.occupied.checked_final, finalize=behavior.occupied.finalize,
    decode_catalog=decode_catalog, catalog_records=catalog_records, authenticate_catalog=authenticate_catalog)
