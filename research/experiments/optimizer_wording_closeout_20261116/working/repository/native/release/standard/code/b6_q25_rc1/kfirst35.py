"""One count-first catalog; all ownership uses the unchanged occupied31 policy."""
import copy
import re
import sys
from types import SimpleNamespace

from .binding import HERE, raw, sha, read, require
from . import guard, occupied31 as occupied, paged_io as io, paged_evidence as evidence
from . import bounded_evidence as codec, grounded34 as grounded
from va.initializer import template, CapacityBlocked

PROFILE = 'B6_Q25_K_FIRST_CATALOG_V1'
ROLE_ALIGNED_PROFILE = 'B6_Q25_K_FIRST_ROLE_ALIGNED_V1'
INSTRUCTIONS = ('Select a practical number of service-level responsibilities for THIS implementation as a baseline for a separate fixed-K optimizer. '
    'First choose k, then describe exactly k distinct implemented responsibilities. Choose granularity from the provided implementation and collaboration evidence. '
    'A class/entity/controller/repository/package/configuration/error handler is not automatically an independent service. '
    'Keep technical layers and supporting details with the capability they support unless evidence justifies a distinct boundary. '
    'Do not invent standard business features absent from the input. Do not fill to the upper bound, and do not minimize k or manufacture varied counts across projects. '
    'Give a concise evidence-based boundary justification and a real supporting TYPE for each role. Support TYPEs are citations, never assigned anchors. '
    'Later ownership may leave a proposed role unused. Outcomes are measured using SM up, Static ICP down, IFN down and NED down; report both NED-5-20 and NED-R. '
    'A modest metric tradeoff can still be a useful seed, but do not invent scores or sacrifice boundaries just to improve a ratio. Return only the exact response format.')


def catalog_schema(admitted):
    item = grounded.catalog_schema(admitted)['properties']['services']['items']
    alternatives = []
    for k in range(3, 13):
        # Canonical serialization sorts object keys. The converter's ordered allOf
        # components preserve count -> basis -> roles without changing serializers.
        fields = [('k', dict(type='integer', const=k)),
                  ('boundary_basis', dict(type='string', pattern=io.TEXT % 480)),
                  ('services', dict(type='array', minItems=k, maxItems=k, items=copy.deepcopy(item)))]
        alternatives.append(dict(allOf=[dict(type='object', required=[name], properties={name:shape})
                                        for name, shape in fields]))
    return dict(oneOf=alternatives)


def guard_catalog(payload, model=None, seed=1730):
    lock = guard.lock()
    require(sha((HERE/'PAGED_MODEL_LOCK.json').read_bytes()) ==
            'f48e9d419fb95bda0d1d1372640b35130954442a15ce55de4ec85da1077df468', 'PAGED_LOCK_CHANGED')
    guard.identity(read(HERE/'PAGED_MODEL_LOCK.json'), 'PAGED_LOCK_IDENTITY')
    require(payload.get('model') == lock['target_model'] and model in (None, lock['target_model']), 'PAGED_MODEL')
    require(seed == 1730 and payload.get('options') ==
            dict(num_ctx=32768, num_predict=2048, temperature=0.0, seed=1730), 'K_FIRST_CATALOG_OPTIONS')
    require(set(payload) == {'model','system','prompt','format','stream','truncate','shift','keep_alive','options'}, 'PAGED_REQUEST_FIELDS')
    require(payload['stream'] is payload['truncate'] is payload['shift'] is False and payload['keep_alive'] == '30m', 'PAGED_TRANSPORT')
    return lock


def catalog_request(view, seed=1730):
    admitted = grounded.handles(view)
    context = grounded.planning_context(len(admitted))
    context['counts'] = 'K_plan is the explicit k; K_catalog must equal k; K_final counts occupied roles at completion. Unused roles need no filler TYPEs.'
    body = dict(evidence.base(view), lossy_directed_package_overview=view['overview'], catalog_planning_context=context)
    prompt = (INSTRUCTIONS + ' Emit fields in this exact order: k, boundary_basis, services. '
        'Use an integer k in 3..12, 1..480 compatible English characters for boundary_basis, and exactly k roles. '
        'Each role has only name (1..32 characters), responsibility (1..96), and a real support_type. '
        'Do not return members, destinations, anchors or metric estimates. '
        'This call sees the complete TYPE inventory and a lossy package-call overview, not local source details or the complete graph.\n' + codec.compact(body))
    payload = dict(model=guard.lock()['target_model'], system=io.SYSTEM, prompt=prompt, format=catalog_schema(admitted),
        stream=False, truncate=False, shift=False, keep_alive='30m',
        options=dict(num_ctx=32768, num_predict=2048, temperature=0.0, seed=seed))
    guard_catalog(payload, seed=seed)
    return payload


class Request(io.Request):
    catalog_measure=staticmethod(io.measure)

    def __init__(self, payload, kind, accounting, native, seed=1730):
        if kind != 'catalog':
            super().__init__(payload, kind, accounting, native, seed)
            return
        self.seed=seed; self.payload=payload; self.kind=kind; self.accounting=accounting; self.binding=sha(raw(payload))
        guard_catalog(payload, seed=seed); require(accounting.verified, 'PINNED_TOKENIZER_REQUIRED')
        self.ids=accounting.tokenizer.encode(template(payload)); self.receipt=self.catalog_measure(payload, accounting)
        if not self.receipt['fits']: raise CapacityBlocked('PAGE_CAPACITY_BLOCKED:'+str(self.receipt))
        self.grammar,self.receipt['native']=native.compile_shape(payload['format'])
        self.verify(guard.lock()['target_model'])

    def verify(self, model):
        if self.kind != 'catalog': return super().verify(model)
        guard_catalog(self.payload, model, self.seed)
        require(sha(raw(self.payload)) == self.binding, 'REQUEST_CHANGED')
        return self.receipt


def decode_catalog(value, e, req, received, cell, *, profile=PROFILE):
    require(type(value) is dict and list(value) == ['k','boundary_basis','services'], 'K_FIRST_FIELDS_ORDER')
    require(type(value['k']) is int and 3 <= value['k'] <= 12 and type(value['services']) is list
            and len(value['services']) == value['k'], 'K_FIRST_COUNT')
    require(type(value['boundary_basis']) is str and re.fullmatch(io.TEXT % 480, value['boundary_basis']) is not None, 'K_FIRST_BASIS')
    require(profile in (PROFILE, ROLE_ALIGNED_PROFILE) and cell['profile'] == profile and cell['seed'] == 1730, 'K_FIRST_CELL')
    cat, support = grounded.decode_catalog(dict(services=value['services']), e, req, received, cell)
    support.update(profile=profile, schema='B6_K_FIRST_CATALOG_SUPPORT_V1',
                   k=value['k'], boundary_basis=value['boundary_basis'])
    return cat, support


def catalog_records(support):
    keys = ('profile','cell','input_sha256','input_id','request_sha256','raw_response_sha256','received_sha256',
            'model_identity','source_edition','catalog_source_id','catalog_parent_sha256','projected_catalog_sha256',
            'k','boundary_basis','ownership_assignments')
    return {'CATALOG_PLAN.json': dict(schema='B6_K_FIRST_PLAN_V1', **{k:support[k] for k in keys})}


def authenticate_catalog(store, e, view, cell, accounting, native, required=False, *, profile=PROFILE):
    require(profile in (PROFILE, ROLE_ALIGNED_PROFILE) and cell['profile'] == profile, 'K_FIRST_CELL')
    if not store.exists('CATALOG_SUPPORT.json'):
        require(not required, 'SAVED_CATALOG_SUPPORT_MISSING')
        return
    from .practical30 import authenticated_return
    req=Request(catalog_request(view,cell['seed']), 'catalog', accounting, native, cell['seed'])
    r=authenticated_return(store, 'calls/000', req, None, e, cell)
    require(native.accepts(req.grammar, r['content']), 'SAVED_CATALOG_NATIVE')
    cat,support=decode_catalog(io.parse(r['content']),e,req,r,cell,profile=profile)
    require(store.get('CATALOG_SUPPORT.json') == support, 'SAVED_CATALOG_SUPPORT_CHANGED')
    for name,value in catalog_records(support).items():
        require(store.get(name) == value, 'SAVED_CATALOG_PLAN_CHANGED')
    require(store.get('CATALOG.json') == dict(catalog=cat,source_id=r['source_id'],raw_sha256=sha(r['content'].encode())),
            'SAVED_CATALOG_PROJECTION_CHANGED')


def __getattr__(name):
    return getattr(occupied, name)


policy=SimpleNamespace(io=sys.modules[__name__], ev=SimpleNamespace(catalog_request=catalog_request,
    check_page=evidence.check_page, fitted=occupied.fitted, union=evidence.union),
    checked_final=occupied.checked_final, finalize=occupied.finalize, decode_catalog=decode_catalog,
    catalog_records=catalog_records, authenticate_catalog=authenticate_catalog)
