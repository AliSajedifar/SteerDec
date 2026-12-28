"""Neutral post-baseline commands and assignment-only hard rules (stdlib only).

No model, metric, constructor, native operation or persistence dependency.
Together units here are placement helpers, never optimizer components.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json

VERSION = 'user-intent-plan-v1'
RULE_TYPE = 'user_assignment_rules_v1'
RULE_KEYS = {'pins', 'together', 'separate', 'allowed', 'forbidden'}
FIELDS = {'add_service': ({'ref'}, {'name'}), 'remove_service': ({'service'}, set()),
          'reduce_count': ({'count'}, set()), 'place': ({'entities', 'service'}, {'replace_prior_pin'}),
          'together': ({'entities'}, set()), 'separate': ({'entities'}, set()),
          'forbid': ({'entities', 'services'}, set()), 'allow_only': ({'entities', 'services'}, set())}


class IntentError(ValueError):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(status + ': ' + str(detail))


def require(ok, status, detail):
    if not ok:
        raise IntentError(status, detail)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def decode(text):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, 'INVALID_PLAN', 'Duplicate JSON key: ' + k)
            out[k] = v
        return out
    try:
        return json.loads(text, object_pairs_hook=unique,
                          parse_constant=lambda s: (_ for _ in ()).throw(IntentError('INVALID_PLAN', 'Nonfinite JSON')))
    except (json.JSONDecodeError, TypeError) as exc:
        raise IntentError('INVALID_PLAN', str(exc)) from exc


def ids(value, minimum=1):
    require(type(value) in (list, tuple) and len(value) >= minimum and
            all(type(x) is str and bool(x.strip()) for x in value), 'INVALID_PLAN', 'Nonempty ID list required')
    require(len(set(value)) == len(value), 'INVALID_PLAN', 'Duplicate ID in list')
    return sorted(value)


def empty_rules():
    return dict(pins={}, together=[], separate=[], allowed={}, forbidden={})


def groups(entities, together):
    parents = {e: e for e in entities}
    def root(e):
        while parents[e] != e:
            parents[e] = parents[parents[e]]
            e = parents[e]
        return e
    for group in together:
        require(set(group) <= set(parents), 'INVALID_PLAN', 'Unknown together endpoint')
        for e in group[1:]:
            a, b = root(group[0]), root(e)
            parents[max(a, b)] = min(a, b)
    result = {}
    for e in sorted(parents):
        result.setdefault(root(e), []).append(e)
    return list(result.values())


def normalize_rules(value, entities=None, services=None):
    require(type(value) is dict and set(value) == RULE_KEYS, 'INVALID_PLAN', 'Rule fields must match v1')
    r = deepcopy(value)
    for field in ('pins', 'allowed', 'forbidden'):
        require(type(r[field]) is dict, 'INVALID_PLAN', 'Rule map required: ' + field)
    endpoints = set(r['pins']) | set(r['allowed']) | set(r['forbidden'])
    require(all(type(e) is str and e for e in endpoints), 'INVALID_PLAN', 'Invalid rule entity')
    require(all(type(s) is str and s for s in r['pins'].values()), 'INVALID_PLAN', 'Invalid pin target')
    for field in ('together', 'separate'):
        require(type(r[field]) is list, 'INVALID_PLAN', 'Rule array required')
        r[field] = [ids(g, 2) for g in r[field]]
        if field == 'separate':
            require(all(len(g) == 2 for g in r[field]), 'INVALID_PLAN', 'Separate is exactly pairwise')
        endpoints.update(e for g in r[field] for e in g)
    universe = sorted(endpoints if entities is None else entities)
    require(endpoints <= set(universe), 'INVALID_PLAN', 'Unknown rule entity')
    units = groups(universe, r['together'])
    membership = {e: tuple(g) for g in units for e in g}
    r['together'] = sorted(g for g in units if len(g) > 1)
    r['separate'] = [list(g) for g in sorted(set(map(tuple, r['separate'])))]
    require(all(membership[a] != membership[b] for a, b in r['separate']), 'CONFLICT', 'Separation inside together-group')
    for field in ('allowed', 'forbidden'):
        r[field] = {e: ids(v) for e, v in sorted(r[field].items())}
    if services is not None:
        targets = set(r['pins'].values()) | {s for k in ('allowed', 'forbidden') for v in r[k].values() for s in v}
        require(targets <= set(services), 'CONFLICT', 'Rule requires missing/retired service')
    for unit in units:
        pins = {r['pins'][e] for e in unit if e in r['pins']}
        require(len(pins) <= 1, 'CONFLICT', 'Incompatible pins in together-group: ' + str(unit))
        domain = None if services is None else set(services)
        for e in unit:
            if e in r['allowed']:
                domain = set(r['allowed'][e]) if domain is None else domain & set(r['allowed'][e])
        forbidden = {s for e in unit for s in r['forbidden'].get(e, [])}
        if domain is not None:
            domain -= forbidden
            require(bool(domain), 'CONFLICT', 'Empty group service domain: ' + str(unit))
        if pins:
            p = next(iter(pins))
            require(p not in forbidden and (domain is None or p in domain), 'CONFLICT', 'Pin conflicts with service domain')
    r['pins'] = dict(sorted(r['pins'].items()))
    return r


@dataclass(frozen=True)
class UserAssignmentRules:
    """A typed immutable rule bundle; deliberately does not define components."""
    rules_json: str

    def __post_init__(self):
        normalized = normalize_rules(decode(self.rules_json))
        object.__setattr__(self, 'rules_json', canonical(normalized))

    @classmethod
    def from_rules(cls, value):
        return cls(canonical(value))

    def to_dict(self):
        return {'type': RULE_TYPE, 'rules': decode(self.rules_json)}

    def validate_catalog(self, entities, services):
        normalize_rules(decode(self.rules_json), entities, services)


def check_constraints(owners, rules):
    """Check simultaneous final ownership. Structural coverage is checked by caller."""
    r = decode(rules.rules_json) if type(rules) is UserAssignmentRules else rules
    violations = []
    def add(code, entities):
        violations.append({'code': code, 'entity_ids': sorted(entities)})
    for e, s in r['pins'].items():
        if owners.get(e) != s: add('user_pin', [e])
    for g in r['together']:
        if any(e not in owners for e in g) or len({owners[e] for e in g if e in owners}) != 1:
            add('user_together', g)
    for a, b in r['separate']:
        if a not in owners or b not in owners or owners[a] == owners[b]: add('user_separate', [a, b])
    for e, ss in r['allowed'].items():
        if owners.get(e) not in ss: add('user_allowed', [e])
    for e, ss in r['forbidden'].items():
        if e not in owners or owners[e] in ss: add('user_forbidden', [e])
    return sorted(violations, key=canonical)


def snapshot_id(partition, catalog, rules, lineage):
    return digest(dict(assignment=partition, catalog=catalog, rules=rules, lineage=lineage, version=VERSION))


def resolve(ref, catalog, kind):
    require(type(ref) is str and bool(ref.strip()), 'INVALID_PLAN', 'Invalid ' + kind + ' reference')
    matches = [row['id'] for row in catalog if ref in {row['id'], row.get('handle'), row.get('name'), row.get('fqn')}]
    require(bool(matches), 'INVALID_PLAN', 'Unknown ' + kind + ': ' + ref)
    require(len(set(matches)) == 1, 'NEEDS_CLARIFICATION', {'reference': ref, 'candidates': sorted(set(matches))})
    return matches[0]


def service_namespace(catalog, commands, generated=None):
    # Imported aliases can already be ambiguous. Preserve them until referenced.
    # An owner is distinct from its spelling, even for an imported new: ID.
    owners = {}
    for service in catalog:
        for field in ('id', 'name', 'handle', 'fqn'):
            alias = service.get(field)
            if alias is not None:
                owners.setdefault(alias, set()).add(('existing', service['id']))
    proposed = set()
    for command in commands:
        if command['op'] != 'add_service':
            continue
        ref = command['ref']
        aliases = {ref}
        if 'name' in command:
            aliases.add(command['name'])
        if generated is not None:
            aliases.add(generated[ref])
        for alias in aliases:
            owners.setdefault(alias, set()).add(('new', ref))
        proposed.update(aliases)
    for alias in sorted(proposed):
        require(len(owners[alias]) == 1, 'NEEDS_CLARIFICATION',
                dict(reference=alias, service_owners=sorted(owners[alias])))
    return owners


def validate_plan(plan, base_id, entity_catalog, service_catalog):
    require(type(plan) is dict and set(plan) == {'schema_version', 'base_snapshot_id', 'commands'} and
            plan['schema_version'] == VERSION, 'INVALID_PLAN', 'Exact v1 plan required')
    require(plan['base_snapshot_id'] == base_id, 'STALE_BASE', 'Selected snapshot changed')
    require(type(plan['commands']) is list and 1 <= len(plan['commands']) <= 32, 'INVALID_PLAN', 'Expected 1..32 commands')
    commands = deepcopy(plan['commands'])
    refs = set()
    for c in commands:
        require(type(c) is dict and c.get('op') in FIELDS, 'INVALID_PLAN', 'Unknown command')
        required, optional = FIELDS[c['op']]
        require(required | {'op'} <= set(c) <= required | optional | {'op'}, 'INVALID_PLAN', 'Command fields: ' + c['op'])
        if c['op'] == 'add_service':
            ref = c['ref']; name = c.get('name')
            require(type(ref) is str and ref.startswith('new:') and len(ref) > 4 and ref not in refs,
                    'INVALID_PLAN', 'Unique new: service ref required')
            if 'name' in c:
                require(type(name) is str and 0 < len(name.strip()) <= 120,
                        'INVALID_PLAN', 'Expected a nonblank service name of at most 120 characters')
            refs.add(ref)
    owners = service_namespace(service_catalog, commands)

    def service(alias):
        require(type(alias) is str and alias.strip() and alias in owners,
                'INVALID_PLAN', 'Unknown service: ' + str(alias))
        matches = owners[alias]
        require(len(matches) == 1, 'NEEDS_CLARIFICATION',
                dict(reference=alias, candidates=sorted(key for _, key in matches)))
        kind, key = next(iter(matches))
        require(kind != 'new' or alias == key, 'INVALID_PLAN', 'Use the explicit new: service ref')
        return key

    for c in commands:
        if 'entities' in c:
            c['entities'] = ids([resolve(e, entity_catalog, 'TYPE') for e in ids(c['entities'])])
            require(c['op'] not in ('together', 'separate') or len(c['entities']) >= 2, 'INVALID_PLAN', 'At least two TYPEs')
            require(c['op'] != 'separate' or len(c['entities']) == 2, 'NEEDS_CLARIFICATION', 'Separate must be pairwise')
        if 'service' in c: c['service'] = service(c['service'])
        if 'services' in c: c['services'] = ids([service(s) for s in ids(c['services'])])
        if c['op'] == 'reduce_count':
            require(type(c['count']) is int and c['count'] > 0, 'INVALID_PLAN', 'Positive integer reduction required')
        if 'replace_prior_pin' in c:
            require(type(c['replace_prior_pin']) is bool, 'INVALID_PLAN', 'Boolean pin replacement required')
    return commands


def apply(plan, partition, active_rules, service_catalog, entity_catalog, *, base_snapshot_id, lineage, creation_scope=None):
    """One deterministic greedy batch. No mutation of caller-owned objects."""
    commands = validate_plan(plan, base_snapshot_id, entity_catalog, service_catalog)
    owners = deepcopy(partition); entities = sorted(e['id'] for e in entity_catalog)
    require(set(owners) == set(entities) and len(entities) >= 6, 'NATIVE_LIMIT', 'Exact full TYPE axis, at least six TYPEs')
    catalog = deepcopy(service_catalog); original_services = {s['id'] for s in catalog}
    require(set(owners.values()) == original_services, 'INVALID_PLAN', 'Parent must occupy every declared service')
    rules = normalize_rules(active_rules, entities, original_services); before_rules = deepcopy(rules)
    edit_key = digest(dict(base=base_snapshot_id, commands=commands, lineage=lineage))
    if creation_scope is not None:
        require(type(creation_scope) is str and len(creation_scope)==64, 'BINDING_ERROR', 'Revision/request creation scope required')
        edit_key = digest(dict(version='user-service-creation-v2', scope=creation_scope, commands=commands))
    # Keep the original creation digest over normalized commands. Check the
    # resulting IDs against every alias before applying even the first command.
    refs = {c['ref']: 'U-' + digest([edit_key, c['ref']]) for c in commands if c['op'] == 'add_service'}
    service_namespace(catalog, commands, refs)
    for c in commands:
        if c['op'] == 'add_service':
            sid = refs[c['ref']]
            catalog.append(dict(id=sid, name=c.get('name', sid)))
    def target(s): return refs.get(s, s)
    pins = {}; replacements = []; retired = set(); reductions = []
    for c in commands:
        op = c['op']
        if op == 'place':
            s = target(c['service'])
            for e in c['entities']:
                require(e not in pins or pins[e] == s, 'CONFLICT', 'Conflicting same-batch placement: ' + e)
                old = rules['pins'].get(e)
                if old is not None and old != s:
                    require(c.get('replace_prior_pin', False), 'CONFLICT', 'Explicit replacement required for prior pin: ' + e)
                    replacements.append(dict(entity=e, old=old, new=s))
                pins[e] = s
        elif op in ('together', 'separate'): rules[op].append(c['entities'])
        elif op in ('forbid', 'allow_only'):
            key = 'forbidden' if op == 'forbid' else 'allowed'; ss = {target(s) for s in c['services']}
            for e in c['entities']:
                old = set(rules[key].get(e, ss if key == 'allowed' else []))
                rules[key][e] = sorted(old & ss if key == 'allowed' else old | ss)
                require(bool(rules[key][e]), 'CONFLICT', 'Empty allowed domain')
        elif op == 'remove_service': retired.add(target(c['service']))
        elif op == 'reduce_count': reductions.append(c['count'])
    require(len(reductions) <= 1 and not (reductions and (retired or refs)), 'NEEDS_CLARIFICATION', 'Ambiguous mixed count edits')
    rules['pins'].update(pins)
    services = {s['id'] for s in catalog}
    rules = normalize_rules(rules, entities, services)
    units = groups(entities, rules['together']); by_entity = {e: g for g in units for e in g}
    require(all(e.get('fqn') is None or type(e['fqn']) is str for e in entity_catalog),
            'BINDING_ERROR', 'Invalid qualified TYPE name')
    fqn = {e['id']: e.get('fqn') or e['id'] for e in entity_catalog}
    key = lambda g: tuple(sorted((fqn[e], e) for e in g))
    units.sort(key=key); cap = len(entities) // 2
    require(all(len(g) <= cap for g in units), 'NATIVE_LIMIT', 'Together group exceeds native service capacity')
    # Explicit/persistent pins are simultaneous; transient occupancy is private.
    for g in units:
        dests = {rules['pins'][e] for e in g if e in rules['pins']}
        if dests:
            s = next(iter(dests))
            for e in g: owners[e] = s
    if reductions:
        eligible = sorted(services - set(rules['pins'].values()), key=lambda s: (sum(v == s for v in owners.values()), s))
        require(len(eligible) >= reductions[0], 'CONFLICT', 'Reduction targets protected by pins')
        retired.update(eligible[:reductions[0]])
    require(not retired & set(rules['pins'].values()), 'CONFLICT', 'Retired service has unresolved pin')
    require(not retired & set(refs.values()), 'CONFLICT', 'Cannot create and retire same service')
    services -= retired; catalog = sorted((s for s in catalog if s['id'] in services), key=lambda s: s['id'])
    require(cap > 0 and (len(entities) + cap - 1)//cap <= len(services) <= len(units), 'NATIVE_LIMIT', 'Occupied K/capacity/unit bound')
    declared_rules = deepcopy(rules)
    for e, ss in list(rules['allowed'].items()):
        rules['allowed'][e] = sorted(set(ss) & services)
        require(bool(rules['allowed'][e]), 'CONFLICT', 'Retirement removes last allowed service')
    rules['forbidden'] = {e: sorted(set(ss) & services) for e, ss in rules['forbidden'].items() if set(ss) & services}
    rules = normalize_rules(rules, entities, services)
    trace = []
    def sizes(value): return Counter(value.values())
    def legal(g, dest, retain_donor=False):
        trial = dict(owners); trial.update({e: dest for e in g})
        counts = sizes(trial)
        if any(counts[s] > cap for s in services): return False
        if retain_donor and any(counts[owners[e]] == 0 for e in g): return False
        # Do not create new violations or leave an affected unit illegal.
        old = {canonical(v) for v in check_constraints(owners, rules)}
        bad = check_constraints(trial, rules)
        return all(canonical(v) in old and not (set(v['entity_ids']) & set(g)) for v in bad)
    def move(g, dest, reason):
        prior = {e: owners[e] for e in g}
        owners.update({e: dest for e in g})
        if any(s != dest for s in prior.values()): trace.append(dict(entities=g, before=prior, destination=dest, reason=reason))
    def destinations(g): return sorted((s for s in services if legal(g, s)), key=lambda s: (sizes(owners)[s], s))
    for g in units:
        if len({owners[e] for e in g}) == 1: continue
        current = sorted({owners[e] for e in g} & services, key=lambda s: (-sum(owners[e] == s for e in g), s))
        choices = [s for s in current if legal(g, s)] or destinations(g)
        require(bool(choices), 'NOT_APPLIED_BY_POLICY', {'unit': g, 'stage': 'together'})
        move(g, choices[0], 'together')
    for g in units:
        if owners[g[0]] in retired:
            choices = destinations(g)
            require(bool(choices), 'NOT_APPLIED_BY_POLICY', {'unit': g, 'stage': 'retirement'})
            move(g, choices[0], 'retirement')
    for g in units:
        if any(v['code'] in ('user_allowed', 'user_forbidden') and set(v['entity_ids']) & set(g) for v in check_constraints(owners, rules)):
            choices = destinations(g)
            require(bool(choices), 'NOT_APPLIED_BY_POLICY', {'unit': g, 'stage': 'domain'})
            move(g, choices[0], 'domain')
    for a, b in rules['separate']:
        if owners[a] != owners[b]: continue
        done = False
        for g in sorted((by_entity[a], by_entity[b]), key=lambda g: (len(g), key(g))):
            choices = destinations(g)
            if choices:
                move(g, choices[0], 'separate'); done = True; break
        require(done, 'NOT_APPLIED_BY_POLICY', {'pair': [a, b], 'stage': 'separate'})
    for dest in sorted(services):
        if dest in owners.values(): continue
        chosen = None
        for donor in sorted(services - {dest}, key=lambda s: (-sizes(owners)[s], s)):
            eligible = [g for g in units if all(owners[e] == donor for e in g) and legal(g, dest, True)]
            if eligible: chosen = eligible[0]; break
        require(chosen is not None, 'NOT_APPLIED_BY_POLICY', {'service': dest, 'stage': 'seed'})
        move(chosen, dest, 'occupancy_seed')
    counts = sizes(owners)
    require(set(owners) == set(entities) and set(counts) == services and all(1 <= n <= cap for n in counts.values()),
            'NOT_APPLIED_BY_POLICY', 'Final conservation/occupancy/capacity')
    violations = check_constraints(owners, rules)
    require(not violations, 'NOT_APPLIED_BY_POLICY', violations)
    return dict(assignment=dict(sorted(owners.items())), catalog=catalog, rules=rules,
                declared_rules=declared_rules, prior_rules=before_rules, replacements=replacements,
                retired=sorted(retired), temporary_refs=refs, commands=commands, initialization=trace,
                occupied_K=len(services), capacity=cap,
                mobility_limits=[g for g in units if len(g) > 3], base_snapshot_id=base_snapshot_id)
