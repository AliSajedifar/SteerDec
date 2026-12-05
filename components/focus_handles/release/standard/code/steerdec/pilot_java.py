"""Auditable, bounded Java 8 preparation; independent of the legacy parser.

The inventory covers Java files plus directory traversal failures. Resolution uses
only source declarations in this inventory; it is not a Java compiler or runtime
call graph. Variable/expression receivers and method-local type names are retained
as unresolved observations rather than inferred from data flow.
"""

from __future__ import annotations

import bisect
import hashlib
import os
from pathlib import Path, PurePosixPath
import re


PARSER_VERSION = "javalang-0.13.0"
POLICY_VERSION = "pilot-java-source-v1"
RESOLUTION_VERSION = "pilot-java-resolution-v1"


def _roots(values):
    result = []
    for value in values:
        path = PurePosixPath(str(value).replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts or ":" in str(path):
            raise ValueError("Source/excluded roots must be project-relative paths")
        result.append(str(path))
    return tuple(sorted(set(result)))


def _under(path, roots):
    return any(root == "." or path == root or path.startswith(root + "/") for root in roots)


def source_inventory(root, source_roots=("src",), excluded_roots=()):
    """Return sorted source fingerprints without importing or invoking a parser.

    Included rows contain their exact UTF-8 source text (newlines preserved).
    Excluded Java files are hashed but their text is not retained. The stable
    fingerprint fields are path, inventory_disposition, reason, and sha256.
    """
    root = Path(root).resolve()
    source_roots, excluded_roots = _roots(source_roots), _roots(excluded_roots)
    if not root.is_dir() or not source_roots:
        raise ValueError("An existing project and explicit nonempty source roots are required")
    for source_root in source_roots:
        candidate = root / source_root
        if not candidate.is_dir() or candidate.is_symlink():
            raise ValueError(f"Source root is missing or is a symlink: {source_root}")
    rows = []

    def failure(error):
        path = Path(error.filename).relative_to(root).as_posix()
        rows.append(dict(path=path, disposition="scan_error", inventory_disposition="scan_error",
                         reason="directory_read_failure", sha256=None, error=str(error)))

    for current, dirs, files in os.walk(root, followlinks=False, onerror=failure):
        dirs.sort()
        for name in list(dirs):
            directory = Path(current) / name
            if directory.is_symlink():
                relative = directory.relative_to(root).as_posix()
                disposition = ("scan_error" if _under(relative, source_roots)
                               and not _under(relative, excluded_roots) else "excluded")
                rows.append(dict(path=relative + "/", disposition=disposition,
                                 inventory_disposition=disposition, reason="symlink_directory",
                                 sha256=None))
                dirs.remove(name)
        for name in sorted(files):
            path = Path(current) / name
            if path.suffix.lower() != ".java":
                continue
            relative = path.relative_to(root).as_posix()
            if _under(relative, excluded_roots):
                disposition, reason = "excluded", "excluded_root"
            elif not _under(relative, source_roots):
                disposition, reason = "outside_source_roots", "outside_explicit_source_roots"
            else:
                disposition, reason = "included", "explicit_source_root"
            row = dict(path=relative, disposition=disposition,
                       inventory_disposition=disposition, reason=reason, sha256=None)
            if path.is_symlink():
                row.update(disposition="read_error", inventory_disposition="read_error",
                           reason="symlink_source")
            else:
                try:
                    raw = path.read_bytes()
                    row["sha256"] = hashlib.sha256(raw).hexdigest()
                    row["size_bytes"] = len(raw)
                    if disposition == "included":
                        try:
                            row["source_text"] = raw.decode("utf-8")
                        except UnicodeDecodeError:
                            row.update(disposition="decode_error", inventory_disposition="decode_error",
                                       reason="strict_utf8_decode_failure")
                except OSError as exc:
                    row.update(disposition="read_error", inventory_disposition="read_error",
                               reason="file_read_failure", error=str(exc))
            rows.append(row)
    return sorted(rows, key=lambda row: row["path"])


def _parser_class(javalang):
    class SpannedParser(javalang.parser.Parser):
        pass

    # Token markers remain private to this subclass, pinned to javalang 0.13.0.
    for name in ("parse_class_or_interface_declaration", "parse_member_declaration",
                 "parse_interface_body_declaration", "parse_annotation_type_element_declaration",
                 "parse_primary", "parse_selector"):
        original = getattr(javalang.parser.Parser, name)

        def wrapped(self, original=original, hook=name):
            start = self.tokens.marker
            value = original(self)
            if isinstance(value, javalang.ast.Node):
                value._pilot_tokens = (start, self.tokens.marker)
                if hook == "parse_selector":
                    value._pilot_expression_receiver = True
            return value

        setattr(SpannedParser, name, wrapped)
    return SpannedParser


def _walk(node, javalang, ancestors=()):
    if isinstance(node, (tuple, list)):
        for child in node:
            yield from _walk(child, javalang, ancestors)
        return
    if not isinstance(node, javalang.ast.Node):
        return
    yield node, ancestors
    for attr in node.attrs:
        yield from _walk(getattr(node, attr), javalang, ancestors + (node,))


class _Source:
    def __init__(self, text, tokens):
        self.text, self.tokens = text, tokens
        self.lines = [0] + [i + 1 for i, char in enumerate(text) if char == "\n"]

    def offset(self, token):
        return self.lines[token.position.line - 1] + token.position.column - 1

    def span(self, node, documentation=False):
        first, stop = node._pilot_tokens
        start = self.offset(self.tokens[first])
        last = self.tokens[stop - 1]
        end = self.offset(last) + len(last.value)
        doc = getattr(node, "documentation", None)
        if documentation and doc:
            doc_start = self.text.rfind(doc, 0, start)
            if doc_start < 0:
                raise ValueError("Attached documentation could not be located in exact source")
            start = doc_start
        return self.offset_span(start, end)

    def offset_span(self, start, end):
        return dict(start_offset=start, end_offset=end,
                    start_line=bisect.bisect_right(self.lines, start),
                    end_line=bisect.bisect_right(self.lines, max(start, end - 1)))

    def documentation_span(self, node):
        documentation = getattr(node, "documentation", None)
        if not documentation:
            return None
        start = self.span(node, documentation=True)["start_offset"]
        return self.offset_span(start, start + len(documentation))

    def excerpt(self, span):
        return self.text[span["start_offset"]:span["end_offset"]]

    def signature(self, node):
        first, stop = node._pilot_tokens
        depth = 0
        for index in range(first, stop):
            value = self.tokens[index].value
            if value == "(":
                depth += 1
            elif value == ")":
                depth -= 1
            elif value == "{" and depth == 0:
                return self.text[self.offset(self.tokens[first]):self.offset(self.tokens[index])].strip()
        return self.excerpt(self.span(node)).strip()


def _type_name(node):
    parts = []
    while node is not None:
        parts.append(node.name)
        node = getattr(node, "sub_type", None)
    return ".".join(parts)


def _variables(node, javalang, direct_fields=False):
    if direct_fields:
        body = getattr(node, "body", ()) or ()
        body = getattr(body, "declarations", body)
        return {decl.name for member in body if isinstance(member, javalang.tree.FieldDeclaration)
                for decl in member.declarators}
    result = set()
    for child, _ in _walk(node, javalang):
        if isinstance(child, (javalang.tree.VariableDeclarator, javalang.tree.FormalParameter,
                              javalang.tree.CatchClauseParameter)):
            result.add(child.name)
        elif isinstance(child, javalang.tree.LambdaExpression):
            result.update(p if isinstance(p, str) else getattr(p, "member", getattr(p, "name", ""))
                          for p in child.parameters)
    return result


def parse_project(root, source_roots=("src",), excluded_roots=()):
    """Parse audited sources into JSON-serializable evidence and simple edges.

    Offsets are zero-based Unicode character indices, end-exclusive; lines are
    one-based, inclusive. Missing dependencies fail explicitly. Included-source
    failures and duplicate identities produce blocking issues, never readiness.
    """
    import javalang

    if javalang.__version__ != "0.13.0":
        raise RuntimeError("Audited parser requires javalang==0.13.0")
    files = source_inventory(root, source_roots, excluded_roots)
    entities, issues, observations, units = [], [], [], []
    aliases, conflicts, type_fields = {}, set(), {}
    type_classes = (javalang.tree.ClassDeclaration, javalang.tree.InterfaceDeclaration,
                    javalang.tree.EnumDeclaration, javalang.tree.AnnotationDeclaration)
    eligible_classes = (javalang.tree.ClassDeclaration, javalang.tree.InterfaceDeclaration)
    executable_classes = (javalang.tree.MethodDeclaration, javalang.tree.ConstructorDeclaration)
    parser = _parser_class(javalang)

    def issue(code, path, message, **extra):
        issues.append(dict(code=code, path=path, message=message, blocking=True, **extra))

    def alias(name, owner, path):
        aliases.setdefault(name, []).append((owner, path))

    for row in files:
        if row["disposition"] in {"read_error", "decode_error", "scan_error"}:
            issue(row["disposition"], row["path"], row["reason"])
        if row["disposition"] != "included":
            continue
        text = row["source_text"]
        if re.search(r"\\u+[0-9a-fA-F]{4}", text):
            row["disposition"] = "unsupported_syntax"
            row["reason"] = "unicode_escape_offsets_unsupported"
            issue("unsupported_syntax", row["path"], row["reason"])
            continue
        try:
            from .java_text_blocks import tokenize
            tokens = list(tokenize(text))
            tree = parser(tokens).parse()
            source = _Source(text, tokens)
            package = tree.package.name if tree.package else ""
            imports = [dict(path=i.path, wildcard=i.wildcard, static=i.static) for i in tree.imports]
            row.update(package=package, imports=imports, eligible_ids=[], non_eligible_types=[])
            unit = dict(row=row, tree=tree, source=source, package=package, imports=imports,
                        tops=[], type_names={}, local_names={})
            pending = []
            for top in tree.types:
                if top is None:
                    continue
                identity = f"{package}.{top.name}" if package else top.name
                span = source.span(top, documentation=True)
                evidence = dict(entity_id=identity, simple_name=top.name,
                                kind=type(top).__name__.removesuffix("Declaration").lower(),
                                source_path=row["path"], source_sha256=row["sha256"], span=span,
                                declaration=source.signature(top), documentation=top.documentation or "",
                                documentation_span=source.documentation_span(top))
                if not isinstance(top, eligible_classes):
                    evidence.update(eligible=False, excerpt=source.excerpt(span))
                    row["non_eligible_types"].append(evidence)
                    pending.append((identity, None))
                    continue
                evidence.update(nested=[], methods=[])
                unit["tops"].append((top, evidence))
                unit["type_names"][id(top)] = identity
                type_fields.setdefault(identity, set()).update(_variables(top, javalang, True))
                pending.append((identity, identity))
                for named_type, _ in _walk(top, javalang):
                    if not isinstance(named_type, type_classes):
                        continue
                    body = getattr(named_type, "body", ()) or ()
                    body = getattr(body, "declarations", body)
                    for member in body:
                        if not isinstance(member, list):
                            continue
                        # javalang represents initializer blocks as bare lists.
                        # Retain their local-name shadows only on descendants of
                        # that initializer; do not export these names as members.
                        descendants = [n for statement in member for n, _ in _walk(statement, javalang)]
                        names = {n.name for n in descendants if isinstance(n, type_classes)}
                        for descendant in descendants:
                            unit["local_names"].setdefault(id(descendant), set()).update(names)
                for child, ancestors in _walk(top, javalang):
                    if child is top:
                        continue
                    if isinstance(child, type_classes):
                        child_span = source.span(child, documentation=True)
                        enclosing = next((p for p in reversed(ancestors) if isinstance(p, type_classes)), top)
                        enclosing_name = unit["type_names"].get(id(enclosing), identity)
                        enclosing_body = getattr(enclosing, "body", ()) or ()
                        enclosing_body = getattr(enclosing_body, "declarations", enclosing_body)
                        direct_member = any(member is child for member in enclosing_body)
                        local = not direct_member or any(isinstance(p, executable_classes +
                            (javalang.tree.ClassCreator, javalang.tree.InnerClassCreator)) for p in ancestors)
                        suffix = f"<local@{child_span['start_offset']}>.{child.name}" if local else child.name
                        qualified = f"{enclosing_name}.{suffix}"
                        unit["type_names"][id(child)] = qualified
                        type_fields.setdefault(qualified, set()).update(_variables(child, javalang, True))
                        evidence["nested"].append(dict(name=child.name, qualified_name=qualified,
                            owner_id=identity, kind=type(child).__name__.removesuffix("Declaration").lower(),
                            local=local, eligible=False, span=child_span,
                            declaration=source.signature(child), documentation=child.documentation or "",
                            documentation_span=source.documentation_span(child)))
                        if not local:
                            pending.append((qualified, identity))
                    elif isinstance(child, (javalang.tree.ClassCreator, javalang.tree.InnerClassCreator)) and child.body is not None:
                        child_span = source.span(child)
                        evidence["nested"].append(dict(name="<anonymous>",
                            qualified_name=f"{identity}.<anonymous@{child_span['start_offset']}>",
                            owner_id=identity, kind="anonymous", local=True, eligible=False,
                            span=child_span, declaration="new " + _type_name(child.type), documentation=""))
                    elif isinstance(child, executable_classes):
                        evidence["methods"].append(dict(name=child.name,
                            kind="constructor" if isinstance(child, javalang.tree.ConstructorDeclaration) else "method",
                            span=source.span(child, documentation=True), signature=source.signature(child),
                            documentation=child.documentation or "",
                            documentation_span=source.documentation_span(child)))
                evidence["nested"].sort(key=lambda item: item["span"]["start_offset"])
                evidence["methods"].sort(key=lambda item: item["span"]["start_offset"])
            # Commit a file's evidence only after its complete span audit succeeds.
            for name, owner in pending:
                alias(name, owner, row["path"])
            for _, evidence in unit["tops"]:
                entities.append(evidence)
                row["eligible_ids"].append(evidence["entity_id"])
            units.append(unit)
            row["disposition"] = "parsed"
        except (javalang.parser.JavaSyntaxError, javalang.tokenizer.LexerError, TypeError,
                IndexError, AttributeError, ValueError) as exc:
            row["disposition"] = "parse_error"
            row["reason"] = "java8_parse_or_span_failure"
            row["eligible_ids"] = []
            issue("parse_error", row["path"], f"{type(exc).__name__}: {exc}")

    for name, values in sorted(aliases.items()):
        if len(values) > 1:
            conflicts.add(name)
            issue("identity_conflict", values[0][1], f"Duplicate qualified identity: {name}",
                  entity_id=name, paths=[value[1] for value in values])

    def resolve(raw, unit, ancestors, receiver, node):
        first, *remaining = raw.split(".")
        suffix = "." + ".".join(remaining) if remaining else ""
        enclosing_types = [p for p in ancestors if isinstance(p, type_classes)]
        executable = next((p for p in reversed(ancestors) if isinstance(p, executable_classes)), None)
        parameter_names = {p.name for n in ancestors for p in (getattr(n, "type_parameters", None) or [])}
        if first in parameter_names:
            return "unresolved", None, [], "type_parameter"
        if first in unit["local_names"].get(id(node), set()):
            return "unresolved", None, [], "initializer_local_type_scope_not_resolved"
        if receiver:
            field_scopes = [n for n in ancestors if isinstance(n, type_classes +
                (javalang.tree.ClassCreator, javalang.tree.InnerClassCreator))]
            variables = set().union(*(_variables(n, javalang, True) for n in field_scopes))
            if executable is not None:
                variables |= _variables(executable, javalang)
            elif field_scopes:
                # Initializer blocks have no executable AST owner. Over-approximate
                # their variable scope instead of mistaking a variable for a type.
                variables |= _variables(field_scopes[-1], javalang)
            if first in variables or first in {"this", "super"}:
                return "unresolved", None, [], "variable_or_expression_receiver"
        if executable is not None:
            local_names = {n.name for n, _ in _walk(executable, javalang) if isinstance(n, type_classes)}
            if first in local_names:
                return "unresolved", None, [], "method_local_type_scope_not_resolved"

        def found(names, reason):
            names = sorted(set(n for n in names if n in aliases))
            if not names:
                return None
            if receiver:
                # Java expression names can select a static field even when a
                # nested type has the same name. Never turn that into a type call.
                for name in names:
                    parts = name.split(".")
                    if any(parts[i] in type_fields.get(".".join(parts[:i]), set())
                           for i in range(1, len(parts))):
                        return "unresolved", None, names, "qualified_member_variable_shadow"
            owners = sorted(set(owner for n in names for owner, _ in aliases[n] if owner is not None))
            if len(names) > 1 or any(n in conflicts for n in names):
                return "ambiguous", None, names, reason + "_ambiguous"
            if not owners:
                return "external", None, names, "non_eligible_declared_type"
            return "resolved", owners[0], names, reason

        for enclosing in reversed(enclosing_types):
            qualified = unit["type_names"].get(id(enclosing))
            if qualified:
                candidates = [qualified + "." + raw]
                if first == enclosing.name:
                    candidates.append(qualified + suffix)
                result = found(candidates, "lexical_type")
                if result:
                    return result
        if "." in raw:
            result = found([raw], "exact_qualified_type")
            if result:
                return result
        explicit = [i["path"] + suffix for i in unit["imports"]
                    if not i["wildcard"] and i["path"].split(".")[-1] == first]
        if explicit:
            if len(set(explicit)) > 1:
                return "ambiguous", None, sorted(set(explicit)), "explicit_import_ambiguous"
            result = found(explicit, "explicit_import")
            return result or ("external", None, explicit, "imported_type_outside_eligible_project")
        same = f"{unit['package']}.{raw}" if unit["package"] else raw
        result = found([same], "same_package")
        if result:
            return result
        wildcard = [i["path"] + "." + raw for i in unit["imports"] if i["wildcard"]]
        result = found(wildcard, "wildcard_internal_candidate")
        return result or ("unresolved", None, [], "no_scoped_internal_type_match")

    for unit in units:
        source, row = unit["source"], unit["row"]
        for top, entity in unit["tops"]:
            for child, ancestors in _walk(top, javalang):
                kind, receiver = None, False
                if isinstance(child, (javalang.tree.ClassCreator, javalang.tree.InnerClassCreator)):
                    kind, raw = "constructor", _type_name(child.type)
                elif isinstance(child, javalang.tree.MethodInvocation):
                    raw = child.qualifier or ""
                    expression = getattr(child, "_pilot_expression_receiver", False)
                    if not raw and not expression:
                        continue  # Unqualified calls do not expose a type receiver.
                    kind, receiver = "qualified_invocation", True
                    raw = raw or "<expression>"
                if kind is None:
                    continue
                try:
                    span = source.span(child)
                except (AttributeError, IndexError, ValueError) as exc:
                    issue("relation_span_failure", row["path"], f"{type(exc).__name__}: {exc}")
                    continue
                if raw == "<expression>" or isinstance(child, javalang.tree.InnerClassCreator):
                    status, target, candidates, reason = "unresolved", None, [], "expression_receiver"
                else:
                    status, target, candidates, reason = resolve(raw, unit, ancestors, receiver, child)
                if entity["entity_id"] in conflicts:
                    status, target, candidates, reason = "ambiguous", None, candidates, "source_identity_conflict"
                token = f"{row['path']}:{span['start_offset']}:{span['end_offset']}:{kind}:{raw}"
                observations.append(dict(observation_id="relation:" + hashlib.sha256(token.encode()).hexdigest()[:24],
                    source_id=entity["entity_id"], source_path=row["path"], raw_target=raw, kind=kind,
                    span=span, status=status, target_id=target, candidates=candidates, reason=reason,
                    excerpt=source.excerpt(span)))
    observations.sort(key=lambda item: (item["source_path"], item["span"]["start_offset"], item["kind"]))
    edges = sorted({tuple(sorted((o["source_id"], o["target_id"]))) for o in observations
                    if o["status"] == "resolved" and o["source_id"] != o["target_id"]
                    and o["source_id"] not in conflicts and o["target_id"] not in conflicts})
    return dict(parser_version=PARSER_VERSION, policy_version=POLICY_VERSION,
                resolution_version=RESOLUTION_VERSION, inventory_scope="Java files and traversal failures",
                span_convention="zero-based Unicode character offsets, end-exclusive; one-based inclusive lines",
                files=files, entities=sorted(entities, key=lambda item: (item["entity_id"], item["source_path"])),
                observations=observations, edges=[list(pair) for pair in edges],
                issues=sorted(issues, key=lambda item: (item["path"], item["code"], item["message"])))
