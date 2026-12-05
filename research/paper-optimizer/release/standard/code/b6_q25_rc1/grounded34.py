"""Catalog-only implementation citations; ownership remains occupied31."""
import copy
from types import SimpleNamespace

from .binding import raw, sha, require
from . import occupied31 as occupied, paged_io as io, paged_evidence as evidence
from . import bounded_evidence as codec

PROFILE = 'B6_Q25_GROUNDED_CATALOG_V1'
OBJECTIVES = ('For this catalog decision, the required outcome objectives are higher SM and lower Static ICP, IFN, NED-5-20 and NED-R. '
    'Unequal service sizes are allowed; NED is not a demand for equal sizes or a substitute for cohesion and coupling. '
    'The zero-fixed-band-NED feasibility set is only arithmetic context and must not be used as a forced target. '
    'Do not lower IFN merely by adding roles. The host will measure complete partitions; do not invent metric estimates.')
INSTRUCTIONS = ('Propose service responsibilities supported by the supplied implementation inventory, not an idealized redesign of this kind of application. '
    'For every role name one existing TYPE that supports the stated responsibility. '
    'Do not add a role solely because such systems often have payment, shipping, analytics, or another common feature; use only what the supplied evidence supports. '
    'This is a general rule, not a blacklist of those responsibilities when evidence exists. '
    'Do not create one service per layer/package or fill the catalog to its maximum. '
    'Do not choose the minimum count merely to reduce K either. '
    'Choose a justified granularity from the supplied responsibility and dependency evidence. '
    'Citations are evidence references, not assignments: later Qwen ownership may place each cited TYPE anywhere legal. '
    'Roles may remain empty. The package overview is lossy, not a gold architecture.')


def handles(view):
    return [row[0] for row in view['inventory']['types']]


def catalog_schema(admitted):
    shape = copy.deepcopy(io.catalog_schema())
    item = shape['properties']['services']['items']
    item['required'].append('support_type')
    item['properties']['support_type'] = dict(type='string', enum=list(admitted))
    return shape


def planning_context(N):
    return dict(N=N, permitted_catalog_range=[3, 12],
        counts='K_catalog is proposed list length; K_occupied counts nonempty roles at completion. Unused roles need no filler TYPEs.',
        objectives=dict(SM='maximize', Static_ICP='minimize B/T', IFN='minimize R/K; report both R and K',
            NED_5_20='minimize TYPE mass outside inclusive group size 5..20 divided by N',
            NED_R='minimize TYPE mass outside inclusive [N/(2K), 3N/(2K)] divided by N; K is occupied K'),
        zero_fixed_band_NED_feasibility_set=[k for k in range(3, 13) if 5*k <= N <= 20*k],
        feasibility_meaning='Necessary arithmetic size condition only; not a semantic target, hard catalog bound, guarantee, or preferred K.')


def catalog_request(view, seed=1730):
    admitted = handles(view)
    body = dict(evidence.base(view), lossy_directed_package_overview=view['overview'],
                catalog_planning_context=planning_context(len(admitted)))
    prompt = ('Choose a fresh ordered catalog of 3..12 short English service names and responsibilities. K is your actual list length. '
        'Use 1..32 characters for names and 1..96 for responsibilities as allowed by the schema. '
        'Return only name, responsibility and support_type for each proposed role. Do not return members, destinations, anchors or metric estimates. '
        'This call sees the complete TYPE inventory and a lossy package-call overview, not local source details or the complete graph. '
        + INSTRUCTIONS + '\n' + codec.compact(body))
    payload = io.payload(prompt, catalog_schema(admitted), 'catalog', seed)
    payload['system'] += ' ' + OBJECTIVES
    return payload


def decode_catalog(value, e, req, received, cell):
    require(type(value) is dict and set(value) == {'services'} and type(value['services']) is list,
            'CATALOG_SCHEMA')
    projected, citations = [], []
    for i, row in enumerate(value['services'], 1):
        require(type(row) is dict and set(row) == {'name', 'responsibility', 'support_type'}, 'CATALOG_SUPPORT_FIELDS')
        h = row['support_type']
        require(type(h) is str and h in e['components'], 'CATALOG_SUPPORT_UNKNOWN_TYPE')
        projected.append({k: row[k] for k in ('name', 'responsibility')})
        citations.append(dict(service_id=f'S{i:02d}', support_type=h, canonical_id=e['components'][h],
                              name=row['name'], responsibility=row['responsibility']))
    catalog = io.catalog(dict(services=projected))
    support = dict(schema='B6_CATALOG_SUPPORT_V1', profile=PROFILE, cell=cell,
        input_sha256=sha(raw(e)), input_id=e['input_id'], request_sha256=req.binding,
        raw_response_sha256=sha(received['content'].encode()), received_sha256=sha(raw(received)),
        model_identity=received['model_identity'], source_edition=cell['source_edition'],
        catalog_source_id=received['source_id'], catalog_parent_sha256=received['parent_sha256'],
        projected_catalog_sha256=sha(raw(catalog)), citations=citations,
        repeated_support_types=sorted({r['support_type'] for r in citations if
            sum(x['support_type'] == r['support_type'] for x in citations) > 1}),
        ownership_assignments=False, semantic_correctness_certified=False)
    return catalog, support


def authenticate_catalog(store, e, view, cell, accounting, native, required=False):
    """Verify the captured catalog and support even on an already completed resume."""
    if not store.exists('CATALOG_SUPPORT.json'):
        require(not required, 'SAVED_CATALOG_SUPPORT_MISSING')
        return
    from .practical30 import authenticated_return
    req = io.Request(catalog_request(view, cell['seed']), 'catalog', accounting, native, cell['seed'])
    r = authenticated_return(store, 'calls/000', req, None, e, cell)
    require(native.accepts(req.grammar, r['content']), 'SAVED_CATALOG_NATIVE')
    cat, support = decode_catalog(io.parse(r['content']), e, req, r, cell)
    require(store.get('CATALOG_SUPPORT.json') == support, 'SAVED_CATALOG_SUPPORT_CHANGED')
    require(store.get('CATALOG.json') == dict(catalog=cat, source_id=r['source_id'],
            raw_sha256=sha(r['content'].encode())), 'SAVED_CATALOG_PROJECTION_CHANGED')


policy = SimpleNamespace(io=occupied, ev=SimpleNamespace(catalog_request=catalog_request,
    check_page=evidence.check_page, fitted=occupied.fitted, union=evidence.union),
    checked_final=occupied.checked_final, finalize=occupied.finalize,
    decode_catalog=decode_catalog, authenticate_catalog=authenticate_catalog)
