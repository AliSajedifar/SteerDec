"""Frozen, evaluation-only lexical receiver additions. No assignment input.

Legacy records certify receiver owners only. New records certify the narrowly
supported directly declared method dependency, never runtime dispatch.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from .java_text_blocks import tokenize, VERSION as TOKEN_ADAPTER_VERSION
from .pilot_java import _parser_class, _Source, _walk, _type_name

VERSION = 'steerdec-qualified-calls-lexical-direct-enrichment-v2'
PROTOCOL_SHA256 = 'b7befacd4419a310220c7866547d1dcf184c723eaf3b054183e6d3509ecd8ba7'
PRIMITIVES = {'boolean', 'byte', 'short', 'char', 'int', 'long', 'float', 'double'}
OBS_KEYS = {'candidates', 'excerpt', 'kind', 'observation_id', 'raw_target',
            'reason', 'source_id', 'source_path', 'span', 'status', 'target_id'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def keys(value, expected):
    require(type(value) is dict and set(value) == set(expected), 'source_only_schema_required')


@dataclass(frozen=True)
class LexicalView:
    """Canonical detached bytes-as-text; callers cannot mutate extraction state."""
    serialized: str

    @property
    def identity(self):
        return digest(self.serialized.encode('utf-8'))

    def to_dict(self):
        return json.loads(self.serialized)


class Unsupported(Exception):
    pass


def withheld(reason):
    raise Unsupported(reason)


class Extractor:
    def __init__(self, payload):
        import javalang as j
        require(j.__version__ == '0.13.0', 'pinned_parser_required')
        self.j = j
        self.payload = payload
        self.files, self.types = {}, defaultdict(list)
        self.owners = {o['entity_id']: o['source_path'] for o in payload['owners']}
        self.invocations = defaultdict(list)
        self.faults = []
        base = _parser_class(j)
        # Additional declaration locations only; original invocation hooks unchanged.
        class Parser(base):
            pass
        for method in ('parse_variable_declarator', 'parse_resource', 'parse_catch_clause',
                       'parse_local_variable_declaration_statement', 'parse_for_var_control'):
            original = getattr(base, method)
            def hook(parser, original=original):
                start = parser.tokens.marker
                result = original(parser)
                if isinstance(result, j.ast.Node):
                    result._lexical_tokens = (start, parser.tokens.marker)
                    if isinstance(result, (j.tree.ForControl, j.tree.EnhancedForControl)):
                        var = result.var if isinstance(result, j.tree.EnhancedForControl) else result.init
                        if isinstance(var, j.tree.VariableDeclaration):
                            for declarator in var.declarators:
                                declarator._lexical_tokens = result._lexical_tokens
                return result
            setattr(Parser, method, hook)
        for f in payload['files']:
            if f['disposition'] != 'parsed':
                self.faults.append({'path': f['path'], 'reason': 'original_file_not_parsed'})
                continue
            if re.search(r'\\u+[0-9a-fA-F]{4}', f['source_text']):
                self.faults.append({'path': f['path'], 'reason': 'unicode_escape_unsupported'})
                continue
            try:
                tokens = list(tokenize(f['source_text']))
                unit = Parser(tokens).parse()
            except (j.parser.JavaSyntaxError, j.tokenizer.LexerError, TypeError, IndexError):
                self.faults.append({'path': f['path'], 'reason': 'parse_fault'})
                continue
            ctx = {'file': f, 'unit': unit, 'source': _Source(f['source_text'], tokens),
                   'package': unit.package.name if unit.package else ''}
            self.files[f['path']] = ctx
            for node in unit.types:
                name = '.'.join(x for x in (ctx['package'], node.name) if x)
                self.register(node, name, name, None, ctx)
        for entries in self.types.values():
            for typ in entries:
                if typ['owner'] not in self.owners:
                    continue
                if not isinstance(typ['node'], (j.tree.ClassDeclaration, j.tree.InterfaceDeclaration)):
                    continue
                for member in typ['node'].body or []:
                    if isinstance(member, (j.tree.MethodDeclaration, j.tree.ConstructorDeclaration)):
                        env = {p.name: self.binding(p.type, p, 'formal_parameter', typ,
                                                  invalid='varargs_type' if p.varargs else None)
                               for p in member.parameters}
                        type_shadows = {p.name for p in member.type_parameters or []}
                        # Conservative whole-body withholding for local type shadows.
                        type_shadows.update(n.name for n, _ in _walk(member, j)
                            if isinstance(n, j.tree.TypeDeclaration))
                        self.visit(member.body, env, typ, member, type_shadows, ())

    def register(self, node, name, owner, parent, ctx):
        j = self.j
        typ = dict(ctx, node=node, name=name, owner=owner, parent=parent)
        self.types[name].append(typ)
        if not isinstance(node, (j.tree.ClassDeclaration, j.tree.InterfaceDeclaration)):
            return
        for child in node.body or []:
            if isinstance(child, j.tree.TypeDeclaration):
                self.register(child, name + '.' + child.name, owner, typ, ctx)

    def location(self, node, typ):
        src = typ['source']
        if isinstance(node, self.j.tree.FormalParameter):
            a = src.lines[node.position.line - 1] + node.position.column - 1
            first = next(i for i,t in enumerate(src.tokens) if src.offset(t) == a)
            last = next(i for i in range(first, len(src.tokens)-1)
                if src.tokens[i].value == node.name and src.tokens[i+1].value in (',', ')', '['))
            span = src.offset_span(a, src.offset(src.tokens[last]) + len(src.tokens[last].value))
        elif hasattr(node, '_lexical_tokens'):
            start, stop = node._lexical_tokens
            a = src.offset(src.tokens[start]); b = src.offset(src.tokens[stop - 1]) + len(src.tokens[stop - 1].value)
            span = src.offset_span(a, b)
        elif hasattr(node, '_pilot_tokens'):
            span = src.span(node)
        elif node.position:
            # Formal parameter type begins at this exact AST token position.
            a = src.lines[node.position.line - 1] + node.position.column - 1
            token = next(t for t in src.tokens if src.offset(t) == a)
            span = src.offset_span(a, a + len(token.value))
        else:
            withheld('declaration_location_unsupported')
        return {'source_path': typ['file']['path'], 'source_sha256': typ['file']['sha256'],
                'span': span, 'excerpt': src.excerpt(span)}

    def binding(self, declared, node, kind, typ, invalid=None, static=False):
        return {'type': declared, 'node': node, 'kind': kind, 'context': typ,
                'invalid': invalid, 'static': static}

    def visit(self, node, env, typ, method, shadows, ancestors):
        j = self.j
        if isinstance(node, (list, tuple)):
            for child in node:
                self.visit(child, env, typ, method, shadows, ancestors)
            return
        if not isinstance(node, j.ast.Node):
            return
        if isinstance(node, (j.tree.TypeDeclaration, j.tree.LambdaExpression, j.tree.SwitchStatement)):
            # Calls are matched later and retain an explicit unsupported context.
            return
        if isinstance(node, j.tree.MethodInvocation):
            raw = node.qualifier or ('<expression>' if getattr(node, '_pilot_expression_receiver', False) else '')
            if raw:
                span = typ['source'].span(node)
                key = (typ['file']['path'], span['start_offset'], span['end_offset'], raw, typ['owner'])
                self.invocations[key].append((node, env.copy(), typ, method, shadows.copy(), ancestors))
        child_anc = (*ancestors, node)
        if isinstance(node, j.tree.BlockStatement):
            self.visit(node.statements, env.copy(), typ, method, shadows, child_anc)
        elif isinstance(node, (j.tree.LocalVariableDeclaration, j.tree.VariableDeclaration)):
            for d in node.declarators:
                env[d.name] = self.binding(node.type, d, 'local', typ, 'own_initializer')
                self.visit(d.initializer, env, typ, method, shadows, child_anc)
                env[d.name] = self.binding(node.type, d, 'local', typ,
                                          'array_type' if d.dimensions else None)
        elif isinstance(node, j.tree.ForStatement):
            inner = env.copy(); control = node.control
            if isinstance(control, j.tree.EnhancedForControl):
                self.visit(control.iterable, env, typ, method, shadows, child_anc)
                self.visit(control.var, inner, typ, method, shadows, child_anc)
            else:
                self.visit(control.init, inner, typ, method, shadows, child_anc)
                self.visit(control.condition, inner, typ, method, shadows, child_anc)
                self.visit(control.update, inner, typ, method, shadows, child_anc)
            self.visit(node.body, inner, typ, method, shadows, child_anc)
        elif isinstance(node, j.tree.TryStatement):
            inner = env.copy()
            for r in node.resources or []:
                inner[r.name] = self.binding(r.type, r, 'resource', typ, 'own_initializer')
                self.visit(r.value, inner, typ, method, shadows, child_anc)
                inner[r.name] = self.binding(r.type, r, 'resource', typ)
            self.visit(node.block, inner, typ, method, shadows, child_anc)
            for c in node.catches or []:
                catch = env.copy()
                catch[c.parameter.name] = self.binding(c.parameter.types[0], c, 'catch_parameter', typ,
                    'multi_catch' if len(c.parameter.types) != 1 else None)
                self.visit(c.block, catch, typ, method, shadows, child_anc)
            self.visit(node.finally_block, env.copy(), typ, method, shadows, child_anc)
        elif isinstance(node, (j.tree.IfStatement, j.tree.WhileStatement, j.tree.DoStatement)):
            for child in node.children:
                self.visit(child, env.copy(), typ, method, shadows, child_anc)
        elif isinstance(node, j.tree.SynchronizedStatement):
            self.visit(node.lock, env, typ, method, shadows, child_anc)
            self.visit(node.block, env.copy(), typ, method, shadows, child_anc)
        elif isinstance(node, j.tree.ClassCreator):
            # Arguments are in outer scope; anonymous class body is not.
            self.visit(node.arguments, env, typ, method, shadows, child_anc)
            self.visit(node.selectors, env, typ, method, shadows, child_anc)
        else:
            for child in node.children:
                self.visit(child, env, typ, method, shadows, child_anc)

    def type_name(self, declared, context, shadows):
        j = self.j
        if isinstance(declared, str):
            name = declared
        else:
            current = declared
            while current:
                if getattr(current, 'arguments', None) or getattr(current, 'dimensions', None):
                    withheld('generic_or_array_type')
                current = getattr(current, 'sub_type', None)
            name = _type_name(declared)
        cursor = context
        all_shadows = set(shadows)
        while cursor:
            all_shadows.update(p.name for p in getattr(cursor['node'], 'type_parameters', None) or [])
            cursor = cursor['parent']
        if name.split('.')[0] in all_shadows:
            withheld('type_parameter_or_local_type_shadow')
        if name in PRIMITIVES:
            return name
        if '.' in name and name in self.types:  # exact qualified identity
            require(len(self.types[name]) >= 1, 'type_registry')
            if len(self.types[name]) != 1:
                withheld('ambiguous_type_identity')
            return name
        # Lexically enclosing named types and their named member types.
        cursor = context
        while cursor:
            candidates = [candidate for candidate in (cursor['name'] + '.' + name,
                cursor['name'] if cursor['node'].name == name else '') if candidate in self.types]
            if candidates:
                if len(set(candidates)) != 1 or len(self.types[candidates[0]]) != 1:
                    withheld('ambiguous_lexical_type')
                return candidates[0]
            cursor = cursor['parent']
        imports = [i.path + ('.' + name.split('.', 1)[1] if '.' in name else '')
                   for i in context['unit'].imports if not i.wildcard and not i.static
                   and i.path.rsplit('.', 1)[-1] == name.split('.')[0]]
        if imports:
            if len(set(imports)) != 1:
                withheld('ambiguous_explicit_import')
            resolved = imports[0]
        else:
            same = '.'.join(x for x in (context['package'], name) if x)
            if same in self.types:
                resolved = same
            elif name in ('String', 'java.lang.String'):
                resolved = 'java.lang.String'
            elif '.' in name:
                resolved = name  # external exact FQN, never an eligible suffix guess
            elif any(i.wildcard for i in context['unit'].imports):
                withheld('wildcard_type_unavailable')
            else:
                withheld('type_unavailable')
        if len(self.types.get(resolved, [])) > 1:
            withheld('ambiguous_type_identity')
        return resolved

    def variable(self, name, env, typ, method, explicit=False):
        if not explicit and name in env:
            b = env[name]
        else:
            matches = [(f, d) for f in typ['node'].fields for d in f.declarators if d.name == name]
            if len(matches) != 1:
                withheld('own_field_or_lexical_binding_unavailable')
            f, d = matches[0]
            b = self.binding(f.type, f, 'this_field' if explicit else 'field', typ,
                'array_type' if d.dimensions else None, 'static' in f.modifiers)
        if b['invalid']:
            withheld(b['invalid'])
        if 'static' in method.modifiers and (explicit or b['kind'] == 'field' and not b['static']):
            withheld('instance_binding_in_static_context')
        return {**b, 'name': name}

    def receiver(self, node, env, typ, method, ancestors):
        raw = node.qualifier or ''
        if raw == 'this':
            return None
        if re.fullmatch(r'this\.(?:[^\W\d]|[$_])[\w$]*', raw):
            return self.variable(raw[5:], env, typ, method, True)
        if re.fullmatch(r'(?:[^\W\d]|[$_])[\w$]*', raw):
            return self.variable(raw, env, typ, method)
        if ancestors and isinstance(ancestors[-1], self.j.tree.This):
            parent = ancestors[-1]
            if parent.qualifier or parent.prefix_operators or parent.postfix_operators:
                withheld('qualified_this_unsupported')
            chain = parent.selectors or []
            if len(chain) >= 1 and chain[0] is node:
                return None
            if len(chain) >= 2 and chain[1] is node and isinstance(chain[0], self.j.tree.MemberReference):
                return self.variable(chain[0].member, env, typ, method, True)
        withheld('receiver_expression_unsupported')

    def argument_type(self, arg, env, typ, method, shadows):
        j = self.j
        if getattr(arg, 'prefix_operators', None) or getattr(arg, 'postfix_operators', None):
            withheld('argument_operator_unsupported')
        if isinstance(arg, j.tree.Literal) and not arg.selectors:
            value = arg.value
            if value in ('true', 'false'): name = 'boolean'
            elif value.startswith('"'): name = 'java.lang.String'
            elif value.startswith("'"): name = 'char'
            elif value == 'null': withheld('null_argument_unsupported')
            elif re.fullmatch(r'(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9_]+)[lL]?', value):
                name = 'long' if value[-1:] in ('l', 'L') else 'int'
            elif value[-1:] in ('f', 'F'): name = 'float'
            else: name = 'double'
            return name, {'literal': value, 'type': name}
        if isinstance(arg, j.tree.MemberReference) and not arg.qualifier and not arg.selectors:
            b = self.variable(arg.member, env, typ, method)
        elif isinstance(arg, j.tree.This) and not arg.qualifier and len(arg.selectors or []) == 1 and isinstance(arg.selectors[0], j.tree.MemberReference):
            b = self.variable(arg.selectors[0].member, env, typ, method, True)
        else:
            withheld('argument_expression_unsupported')
        name = self.type_name(b['type'], b['context'], shadows)
        return name, {'kind': b['kind'], 'type': name, 'declaration': self.location(b['node'], b['context'])}

    def resolve(self, record):
        span = record['span']
        key = (record['source_path'], span['start_offset'], span['end_offset'], record['raw_target'], record['source_id'])
        matches = self.invocations.get(key, [])
        if len(matches) != 1:
            if matches:
                withheld('ast_identity_ambiguous')
            ctx = self.files.get(record['source_path'])
            if not ctx:
                withheld('source_file_unavailable')
            for candidate, parents in _walk(ctx['unit'], self.j):
                if isinstance(candidate, self.j.tree.MethodInvocation) and ctx['source'].span(candidate) == span:
                    if any(isinstance(p, self.j.tree.LambdaExpression) for p in parents):
                        withheld('lambda_scope_unsupported')
                    if any(isinstance(p, self.j.tree.SwitchStatement) for p in parents):
                        withheld('switch_scope_unsupported')
                    if any(isinstance(p, self.j.tree.ClassCreator) and p.body for p in parents):
                        withheld('anonymous_type_scope_unsupported')
                    if any(isinstance(p, self.j.tree.TypeDeclaration) and any(isinstance(q, (self.j.tree.MethodDeclaration, self.j.tree.ConstructorDeclaration)) for q in parents[:parents.index(p)]) for p in parents):
                        withheld('local_type_scope_unsupported')
                    if not any(isinstance(p, (self.j.tree.MethodDeclaration, self.j.tree.ConstructorDeclaration)) for p in parents):
                        withheld('initializer_context_unsupported')
            withheld('ast_identity_or_context_unsupported')
        node, env, typ, method, shadows, ancestors = matches[0]
        if node.type_arguments:
            withheld('explicit_method_type_arguments')
        b = self.receiver(node, env, typ, method, ancestors)
        if b is None:
            if 'static' in method.modifiers:
                withheld('instance_binding_in_static_context')
            name = typ['name']; proof = {'kind': 'this', 'declaration': self.location(typ['node'], typ)}
        else:
            name = self.type_name(b['type'], b['context'], shadows)
            proof = {'kind': b['kind'], 'name': b['name'], 'declaration': self.location(b['node'], b['context'])}
        targets = self.types.get(name, [])
        if not targets:
            withheld('external_declared_receiver')
        if len(targets) != 1:
            withheld('ambiguous_type_identity')
        target = targets[0]; decl = target['node']; j = self.j
        if target['owner'] not in self.owners or not isinstance(decl, (j.tree.ClassDeclaration, j.tree.InterfaceDeclaration)):
            withheld('out_of_universe_or_excluded_type')
        if getattr(decl, 'type_parameters', None):
            withheld('generic_receiver_declaration')
        methods = [m for m in decl.methods if m.name == node.member]
        if not methods:
            withheld('no_direct_method_inherited_or_unknown')
        if len(methods) != 1:
            withheld('overloaded_name_uncertain')
        member = methods[0]
        if member.type_parameters or any(p.varargs for p in member.parameters):
            withheld('generic_or_varargs_method')
        if len(member.parameters) != len(node.arguments):
            withheld('arity_mismatch')
        modifiers = member.modifiers
        if 'private' in modifiers:
            access = 'same_top_owner_private'
            if typ['owner'] != target['owner']: withheld('inaccessible_private_method')
        elif 'public' in modifiers or isinstance(decl, j.tree.InterfaceDeclaration):
            access = 'public_declared_method'
        elif typ['package'] == target['package']:
            access = 'same_package_method'
        else:
            withheld('inaccessible_or_protected_cross_package')
        # Access to the declared type itself must also be justified.
        cursor = target
        while cursor:
            mods = cursor['node'].modifiers
            if 'private' in mods and typ['owner'] != cursor['owner']:
                withheld('inaccessible_receiver_type')
            if 'public' not in mods and typ['package'] != cursor['package'] and typ['owner'] != cursor['owner']:
                withheld('inaccessible_receiver_type')
            cursor = cursor['parent']
        if node.arguments and (getattr(decl, 'extends', None) or getattr(decl, 'implements', None)):
            withheld('inherited_overload_alternatives_unknown')
        args = []
        for actual, formal in zip(node.arguments, member.parameters):
            expected = self.type_name(formal.type, target, set())
            actual_type, detail = self.argument_type(actual, env, typ, method, shadows)
            if actual_type != expected:
                withheld('argument_conversion_or_type_mismatch')
            args.append({'formal_name': formal.name, 'exact_type': expected, 'actual': detail})
        return {'target_id': target['owner'], 'receiver_fqn': name, 'invoked_member': node.member,
                'binding': proof, 'member_declaration': self.location(member, target),
                'member_signature': target['source'].signature(member),
                'access_proof': access, 'argument_proof': args,
                'proof_category': 'unique_direct_fixed_arity_exact_declared_types'}


def freeze(payload):
    """Strict source-only interface; all foreign outcome/graph/prompt keys reject.

    Source/schema corruption raises ValueError. Parse/unsupported coverage is
    recorded explicitly; no replacement source or observation is synthesized.
    """
    keys(payload, {'schema', 'preparation_id', 'entity_ids', 'files', 'owners', 'observations'})
    require(payload['schema'] == VERSION, 'unsupported_schema')
    require(isinstance(payload['preparation_id'], str), 'preparation_id')
    entities = payload['entity_ids']
    require(type(entities) is list and all(type(e) is str for e in entities) and len(entities) == len(set(entities)), 'entity_universe')
    files = {}
    for f in payload['files']:
        keys(f, {'path', 'sha256', 'source_text', 'disposition'})
        require(f['path'] not in files, 'source_hash_or_duplicate_path')
        if f['source_text'] is None:
            require(f['disposition'] != 'parsed', 'missing_parsed_source')
        else:
            require(type(f['source_text']) is str and digest(f['source_text'].encode('utf-8')) == f['sha256'], 'source_hash_or_duplicate_path')
        files[f['path']] = f
    seen_owners = set()
    for owner in payload['owners']:
        keys(owner, {'entity_id', 'source_path'})
        require(owner['entity_id'] in entities and owner['entity_id'] not in seen_owners and owner['source_path'] in files, 'ownership_universe')
        seen_owners.add(owner['entity_id'])
    require(seen_owners == set(entities), 'ownership_universe')
    ownership = {o['entity_id']: o['source_path'] for o in payload['owners']}
    seen_ids, seen_sites = set(), set()
    for o in payload['observations']:
        keys(o, OBS_KEYS)
        keys(o['span'], {'start_offset', 'end_offset', 'start_line', 'end_line'})
        require(o['kind'] in ('constructor', 'qualified_invocation') and o['status'] in ('resolved', 'unresolved', 'external', 'ambiguous'), 'observation_profile')
        require(o['source_id'] in entities and o['source_path'] in files, 'observation_source')
        require(o['source_path'] == ownership[o['source_id']], 'observation_ownership_mismatch')
        a, b = o['span']['start_offset'], o['span']['end_offset']
        source = files[o['source_path']]['source_text']
        require(type(source) is str, 'observation_source_unavailable')
        require(type(a) is int and type(b) is int and 0 <= a < b <= len(source) and source[a:b] == o['excerpt'], 'observation_span_or_excerpt')
        require(o['span']['start_line'] == source.count('\n', 0, a) + 1 and o['span']['end_line'] == source.count('\n', 0, b - 1) + 1, 'observation_lines')
        token = f"{o['source_path']}:{a}:{b}:{o['kind']}:{o['raw_target']}"
        require(o['observation_id'] == 'relation:' + digest(token.encode())[:24], 'observation_identity_hash')
        site = (o['source_path'], a, b)
        require(o['observation_id'] not in seen_ids and site not in seen_sites, 'duplicate_observation_or_site')
        seen_ids.add(o['observation_id']); seen_sites.add(site)
        if o['status'] == 'resolved':
            require(o['target_id'] in entities, 'legacy_target_outside_universe')
    extractor = Extractor(payload)
    for owner in payload['owners']:
        matches = extractor.types.get(owner['entity_id'], [])
        # Faulted files remain explicit; successfully parsed ownership must match.
        if owner['source_path'] in extractor.files:
            require(len(matches) == 1 and matches[0]['file']['path'] == owner['source_path'] and matches[0]['owner'] == owner['entity_id'], 'source_ownership_mismatch')
    records = []
    for o in sorted(payload['observations'], key=lambda r: (entities.index(r['source_id']), r['observation_id'])):
        record = {'observation': o, 'source_sha256': files[o['source_path']]['sha256'],
                  'observation_sha256': digest(canonical(o).encode())}
        if o['kind'] != 'qualified_invocation':
            record.update(status='excluded', reason='constructor_excluded')
        elif o['status'] == 'resolved':
            record.update(status='included', origin='legacy_resolved_receiver', target_id=o['target_id'],
                limitation='Receiver/top owner retained unchanged; direct member/runtime ownership not certified.')
        elif o['status'] != 'unresolved':
            record.update(status='withheld', reason='original_' + o['status'])
        else:
            try:
                proof = extractor.resolve(o)
            except Unsupported as exc:
                record.update(status='withheld', reason=str(exc))
            else:
                record.update(status='included', origin='new_direct_lexical_declaration', **proof)
        records.append(record)
    return LexicalView(canonical({'version': VERSION, 'preparation_id': payload['preparation_id'],
        'entity_ids': entities, 'protocol_sha256': PROTOCOL_SHA256,
        'input_sha256': digest(canonical(payload).encode()),
        'implementation_sha256': digest(Path(__file__).read_bytes()),
        'parser_facilities_sha256': digest(Path(__file__).with_name('pilot_java.py').read_bytes()),
        'token_adapter_version': TOKEN_ADAPTER_VERSION,
        'token_adapter_sha256': digest(Path(__file__).with_name('java_text_blocks.py').read_bytes()),
        'parser_version': 'javalang-0.13.0', 'records': records, 'file_faults': extractor.faults,
        'accounting': dict(Counter(r.get('origin', r.get('reason')) for r in records)),
        'interpretation': 'Legacy receiver-owner base plus supported direct lexical declarations; not runtime recall.'}))
