"""Candidate flat-array exclusion language; not yet an admitted runtime contract.

Track the excluded sets still containing every emitted handle. Group handles
with the same successor state. A tuple branch ends at the first empty state;
remaining positions use the complete universe. No six-subset enumeration.
For six distinct handles, being contained in a six-set is exactly equality.
Some host-invalid duplicate arrays also remain blocked. This is not uniqueness.
"""
from collections import defaultdict


def schema(universe, forbidden=()):
    u = sorted(universe)
    blocks = sorted({tuple(sorted(b)) for b in forbidden})
    if len(u) < 6 or len(set(u)) != len(u) or any(type(h) is not str for h in u):
        raise ValueError('INVALID_DIRECT_UNIVERSE')
    if len(forbidden) > 10 or any(len(b) != 6 or len(set(b)) != 6 or not set(b) <= set(u) for b in blocks):
        raise ValueError('INVALID_DIRECT_EXCLUSION')
    defs = {}; refs = {}; transitions = {}; branches = []

    def ref(values):
        key = tuple(values)
        if key not in refs:
            name = 'e' + str(len(refs))
            refs[key] = {'$ref': '#/definitions/' + name}
            defs[name] = {'type': 'string', 'enum': list(key)}
        return refs[key]

    any_handle = ref(u)
    membership = {h: sum(1 << i for i, b in enumerate(blocks) if h in b) for h in u}

    def visit(active, prefix):
        if active == 0:
            branches.append({'type': 'array', 'items': prefix + [any_handle] * (6 - len(prefix)),
                             'minItems': 6, 'maxItems': 6, 'additionalItems': False})
            return
        if len(prefix) == 6:
            return
        if active not in transitions:
            groups = defaultdict(list)
            for h in u:
                groups[active & membership[h]].append(h)
            transitions[active] = [(n, ref(group)) for n, group in sorted(groups.items())]
        for successor, handle_ref in transitions[active]:
            visit(successor, prefix + [handle_ref])

    visit((1 << len(blocks)) - 1, [])

    def obj(abstain, focus):
        return dict(type='object', additionalProperties=False, required=['abstain', 'focus'],
                    properties=dict(abstain=dict(const=abstain), focus=focus))

    modes = [obj(True, dict(type='array', const=[]))]
    if branches:
        modes.append(obj(False, branches[0] if len(branches) == 1 else {'anyOf': branches}))
    return {'$schema': 'http://json-schema.org/draft-07/schema#', 'definitions': defs, 'anyOf': modes}
