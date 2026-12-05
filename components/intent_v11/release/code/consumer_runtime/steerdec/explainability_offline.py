"""Pure analysis of completed explanation evidence; no runtime/science imports.

The historical validator is extracted from the locally bound source, unchanged.
No source text from an evidence directory is executed. Schema checking implements
only the frozen schema vocabulary and fails closed for unsupported keywords.
"""
import ast
from collections import Counter
from html import escape
from itertools import combinations
import json
from pathlib import Path, PurePosixPath
import re
import statistics

from .explainability_records import decode, encoded, require, sha

VERSION = 'steerdec-offline-explanation-review-v1'
COMPLETE_INTERFACE = 'weighted-complete-index-tables-own-history-2-v1'


def read_members(directory):
    """Resolve compact-report aliases without escaping the supplied directory."""
    root = Path(directory).resolve()
    data = {}
    for path in root.rglob('*'):
        if path.is_file():
            require(path.resolve().is_relative_to(root), 'source_symlink_escape')
            data[path.relative_to(root).as_posix()] = path.read_bytes()
    aliases = decode(data.get('MANIFEST.json', b'{}')).get('aliases', {})
    def resolve(name, seen):
        require(name not in seen, 'alias_cycle')
        require(not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts
                and ':' not in name and '\\' not in name, 'unsafe_alias')
        if name in aliases:
            return resolve(aliases[name], seen | {name})
        return data[name]
    for name in aliases:
        data[name] = resolve(name, set())
    return data


def frozen_validator(expected_hash=None):
    path = Path(__file__).with_name('explainability_requests.py')
    raw = path.read_bytes()
    require(expected_hash is None or sha(raw) == expected_hash, 'frozen_validator_binding_mismatch')
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if
             isinstance(n, ast.FunctionDef) and n.name == 'validate_interpretation' or
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'PROHIBITED' for t in n.targets)]
    require(len(nodes) == 2, 'frozen_validator_layout')
    env = {'decode': decode, 'require': require, 're': re}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), env)
    return env['validate_interpretation'], env['PROHIBITED'], sha(raw)


def schema_errors(value, schema, path='$'):
    """Complete for the supplied frozen vocabulary, not a general JSON Schema engine."""
    supported = {'type', 'enum', 'properties', 'required', 'additionalProperties',
                 'items', 'uniqueItems', 'maxItems', 'minLength', 'maxLength'}
    if set(schema) - supported:
        return [{'path': path, 'rule': 'unsupported_schema_keyword', 'keys': sorted(set(schema)-supported)}]
    errors = []
    def fail(rule):
        errors.append({'path': path, 'rule': rule})
    types = {'object': dict, 'array': list, 'string': str}
    if 'type' in schema and (schema['type'] not in types or type(value) is not types[schema['type']]):
        fail('type'); return errors
    if 'enum' in schema and value not in schema['enum']:
        fail('enum')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        if set(schema.get('required', [])) - set(value): fail('required')
        if schema.get('additionalProperties') is False and set(value)-set(props): fail('additionalProperties')
        for key in value.keys() & props.keys():
            errors += schema_errors(value[key], props[key], path+'.'+key)
    if isinstance(value, list):
        if len(value) > schema.get('maxItems', len(value)): fail('maxItems')
        if schema.get('uniqueItems') and len({encoded(v) for v in value}) != len(value): fail('uniqueItems')
        for i, item in enumerate(value):
            if 'items' in schema: errors += schema_errors(item, schema['items'], f'{path}[{i}]')
    if isinstance(value, str):
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', len(value)): fail('length')
    return errors


def identifier_size_errors(value, request):
    errors, words, kinds = [], 0, []
    def ids(values, allowed, path):
        if not isinstance(values, list) or len(values) > 6 or any(type(v) is not str for v in values):
            errors.append({'path': path, 'rule': 'identifier_shape_or_limit'}); return
        if len(set(values)) != len(values) or not set(values) <= set(allowed):
            errors.append({'path': path, 'rule': 'invalid_or_cross_namespace_reference'})
    if not isinstance(value, dict) or not isinstance(value.get('interpretations'), list):
        return [{'path': '$', 'rule': 'unknown_due_to_invalid_structure'}]
    ids(value.get('selected_fact_ids'), request['facts'], '$.selected_fact_ids')
    if len(value['interpretations']) > 3: errors.append({'path': '$.interpretations', 'rule': 'item_limit'})
    for i, item in enumerate(value['interpretations']):
        p = f'$.interpretations[{i}]'
        if not isinstance(item, dict):
            errors.append({'path': p, 'rule': 'invalid_structure'}); continue
        for key, allowed in [('fact_ids', request['facts']), ('entity_ids', request['entities']), ('service_ids', request['services'])]:
            ids(item.get(key), allowed, p+'.'+key)
        text = item.get('text')
        if type(text) is not str or not 0 < len(text) <= 1000:
            errors.append({'path': p+'.text', 'rule': 'interpretation_length'})
        if isinstance(text, str):
            words += len(text.split())
            if item.get('kind') == 'review_question' and not text.rstrip().endswith('?'):
                errors.append({'path': p+'.text', 'rule': 'review_question_required'})
        kinds.append(item.get('kind'))
    if words > 160 or kinds.count('model_interpretation') > 1 or kinds.count('review_question') > 2:
        errors.append({'path': '$.interpretations', 'rule': 'interpretation_word_or_kind_limit'})
    return errors


def lexical_matches(value, prohibited):
    rules = [('numeric_literal', re.compile(r'\d')),
             ('literal_identifier_prefix', re.compile(r'\b(?:com\.|org\.|service_)')),
             ('url_literal', re.compile(r'https?://')),
             ('prohibited_phrase', prohibited),
             ('unsupported_origin_or_reasoning_claim', re.compile(r'\b(?:Graph|LLM|Ollama)\b.*\b(?:chose|decided|selected|accepted|committed)\b', re.I))]
    found = []
    for i, item in enumerate(value.get('interpretations', [])) if isinstance(value, dict) else []:
        if not isinstance(item, dict) or not isinstance(item.get('text'), str): continue
        for rule, pattern in rules:
            for match in pattern.finditer(item['text']):
                found.append({'path': f'$.interpretations[{i}].text', 'rule': rule,
                              'start': match.start(), 'end': match.end(), 'matched': match.group()})
    return found


def checked_graph(public):
    """Absence is asserted only for a well-formed declared complete static table."""
    try:
        ids, edges = public['canonical_ids'], public['weighted_edges']
        require(isinstance(ids, list) and all(type(x) is str for x in ids) and len(set(ids)) == len(ids), 'invalid_ids')
        require(isinstance(edges, list), 'missing_edges')
        pairs = set()
        for row in edges:
            require(isinstance(row, list) and len(row) == 3, 'malformed_edge')
            a, b, w = row
            require(type(a) is int and type(b) is int and 0 <= a < b < len(ids)
                    and type(w) is int and w > 0 and (a, b) not in pairs, 'malformed_edge')
            pairs.add((a, b))
        complete = public.get('interface') == COMPLETE_INTERFACE and public.get('complete', True) is True
        return ids, edges, complete, None
    except (KeyError, TypeError, ValueError) as exc:
        return [], [], False, str(exc)


def direct_edge(public, left, right):
    ids, edges, complete, error = checked_graph(public)
    result = {'entity_ids': [left, right], 'scope': 'supplied static snapshot only',
              'fields': ['canonical_ids', 'weighted_edges'], 'status': 'unknown', 'weight': None}
    if error or left not in ids or right not in ids:
        return {**result, 'limitation': error or 'unknown canonical identifier'}
    indices = sorted([ids.index(left), ids.index(right)])
    hits = [(i, row) for i, row in enumerate(edges) if row[:2] == indices]
    if hits:
        return {**result, 'status': 'observed_direct_edge', 'weight': hits[0][1][2],
                'canonical_indices': indices, 'edge_row': hits[0][0]}
    return {**result, 'status': 'absent_in_supplied_snapshot' if complete else 'unknown',
            'canonical_indices': indices, 'limitation': 'No real-system absence claim; paths are not direct edges.' if complete else 'Incomplete graph; absence unknown.'}


def incident_edges(public, entity):
    ids, edges, complete, error = checked_graph(public)
    result = {'entity_id': entity, 'scope': 'supplied static snapshot only', 'status': 'unknown',
              'count': None, 'weight': None, 'fields': ['canonical_ids', 'weighted_edges']}
    if error or entity not in ids:
        return {**result, 'limitation': error or 'unknown canonical identifier'}
    index = ids.index(entity)
    rows = [i for i, edge in enumerate(edges) if index in edge[:2]]
    return {**result, 'status': 'observed' if complete else 'unknown',
            'count': len(rows) if complete else None,
            'weight': sum(edges[i][2] for i in rows) if complete else None,
            'observed_rows': rows, 'observed_partial_count': len(rows),
            'limitation': 'Structural evidence only; no inference of real-world importance.'}


def focus_differences(current, history):
    valid = lambda x: isinstance(x, list) and all(type(v) is str for v in x) and len(x) == len(set(x))
    if not valid(current) or not isinstance(history, list):
        return {'status': 'unknown', 'reason': 'missing or malformed focus/history'}
    comparisons = []
    for index, previous in enumerate(history):
        if not isinstance(previous, dict) or not valid(previous.get('focus')):
            comparisons.append({'history_index': index, 'status': 'unknown'}); continue
        old = previous['focus']
        comparisons.append({'history_index': index, 'status': 'observed', 'attempt': previous.get('attempt'),
                            'previous_order': old, 'current_order': current,
                            'ordered_equal': old == current, 'set_equal': set(old) == set(current),
                            'removed': [x for x in old if x not in current],
                            'added': [x for x in current if x not in old]})
    return {'status': 'observed', 'visible_prior_count': len(history), 'comparisons': comparisons,
            'scope': 'original proposal-visible history only; no same-attempt outcome input'}


def snapshot_queries(content):
    """The signature accepts only original focus prompt content, never a card/result."""
    try:
        snapshot = content['snapshot']
        public = decode(snapshot['original_public_json_verbatim'])
        history = decode(snapshot['original_history_json_verbatim'])
        focus = content['ordered_locked_focus']
        require(isinstance(focus, list) and all(type(x) is str for x in focus), 'malformed_focus')
        return {'status': 'observed', 'snapshot_sha256': sha(encoded(snapshot)),
                'provenance': 'payload.prompt (decoded)/content/snapshot; proposal-visible inputs only',
                'direct_edges': [direct_edge(public, a, b) for a, b in combinations(focus, 2)],
                'incident_edges': [incident_edges(public, x) for x in focus],
                'focus_history': focus_differences(focus, history)}
    except (KeyError, TypeError, ValueError) as exc:
        return {'status': 'unknown', 'reason': str(exc)}


def paragraph_references(item, request):
    refs = item.get('fact_ids', [])
    facts = request['facts']
    missing = [x for x in refs if x not in facts]
    resource_only = bool(refs) and all(x.endswith(':resources') for x in refs)
    return {'fact_ids': refs, 'missing': missing,
            'reference_resolution': 'unknown' if missing or not refs else 'resolved',
            'semantic_entailment': 'unknown', 'resource_only': resource_only,
            'limitation': 'Resources alone do not support outcome, score or ownership claims.' if resource_only else
                          'Reference membership is not entailment. Global selections do not supply paragraph-level support.'}


def analyze_members(members):
    """One archived-output replay. Returns derived data without writing any input."""
    prefix = 'evidence/' if 'evidence/ACCOUNTING.json' in members else ''
    def get(name): return decode(members[prefix+name])
    accounting, result = get('ACCOUNTING.json'), get('RESULT.json')
    validate, prohibited, validator_hash = frozen_validator(result.get('source_binding', {}).get('files', {}).get('steerdec/explainability_requests.py'))
    events = [decode(x) for x in members.get(prefix+'ledger/ledger.jsonl', b'').splitlines() if x.strip()]
    transport = {e['payload']['job_id']: e['payload']['data'] for e in events
                 if e.get('event') == 'provider' and e['payload'].get('kind') == 'transport_result'}
    notes = decode(members.get('review/CLAIM_REVIEW.json', b'{}')).get('jobs', [])
    if not notes: notes = decode(members.get('review/CLAIM_REVIEW.json', b'{}')).get('annotations', [])
    if not notes:
        review = decode(members.get('review/CLAIM_REVIEW.json', b'{}'))
        notes = next((v for v in review.values() if isinstance(v, list) and v and isinstance(v[0], dict) and 'job_id' in v[0]), [])
    jobs = []
    for row in accounting.get('successor', {}).get('attempts', []):
        job_id, original = row['job_id'], row['result']
        request_member = prefix+'grounding/'+job_id.replace(':', '-')+'.json'
        base = {'job_id': job_id, 'original_status': original.get('status'),
                'original_reason': original.get('reason'), 'original_reason_present': 'reason' in original,
                'request_member': request_member, 'semantic_review': {'status': 'not_globally_verified',
                'annotations': [n for n in notes if n['job_id'] == job_id], 'annotation_source': 'review/CLAIM_REVIEW.json' if notes else None}}
        try:
            request = decode(members[request_member])
            ref = original['response_reference']; response_member = prefix+ref['member']
            raw = members[response_member]
            require(sha(raw) == ref['sha256'] and len(raw) == ref['bytes'], 'response_hash_or_length_mismatch')
            envelope = decode(raw); narrative = envelope[ref.get('content_field', 'response')]
            value = decode(narrative)
        except (KeyError, ValueError, TypeError) as exc:
            jobs.append({**base, 'availability': 'unknown', 'reason': str(exc)}); continue
        try:
            historical = validate(narrative, request)
        except ValueError as exc:
            historical = {'status': 'rejected', 'reason': str(exc)}
        schema = schema_errors(value, request['payload']['format'])
        identifiers = identifier_size_errors(value, request)
        matches = lexical_matches(value, prohibited)
        record = transport.get(job_id, {})
        completed = envelope.get('done') is True and envelope.get('done_reason') == 'stop' and record.get('status') == 200
        elapsed = record.get('elapsed_seconds')
        jobs.append({**base, 'availability': 'available', 'response_member': response_member,
                     'response_sha256': sha(raw), 'request_sha256': sha(members[request_member]),
                     'transport_completion': {'status': 'complete' if completed else 'unknown',
                         'http_status': record.get('status'), 'done': envelope.get('done'),
                         'done_reason': envelope.get('done_reason'), 'elapsed_seconds': elapsed,
                         'deadline_seconds': 300, 'within_recorded_deadline': elapsed <= 300 if isinstance(elapsed, (int, float)) else None},
                     'schema': {'status': 'pass' if not schema else 'fail', 'errors': schema,
                         'scope': 'frozen JSON Schema vocabulary, unsupported keywords fail closed'},
                     'namespace_identifier_size': {'status': 'pass' if not identifiers else 'fail', 'errors': identifiers},
                     'lexical_policy': {'status': 'pass' if not matches else 'fail', 'matches': matches,
                         'span_unit': 'zero-based Unicode character offsets in decoded JSON text; end exclusive',
                         'meaning': 'Contract violations; digits and identifier literals do not prove fabrication.'},
                     'historical_replay': {'status': historical['status'], 'reason': historical.get('reason'),
                         'matches_original': historical['status'] == original.get('status') and historical.get('reason') == original.get('reason')},
                     'paragraphs': [paragraph_references(item, request) for item in value['interpretations']],
                     'snapshot_queries': snapshot_queries(decode(request['payload']['prompt'])['content']) if request['product'] == 'focus' else None})
    cards = {name: decode(raw) for name, raw in members.items() if name.startswith(prefix+'deterministic/') and name.endswith('.json')}
    after = [e['payload']['data']['decision'] for e in events if e.get('event') == 'provider'
             and e['payload'].get('kind') == 'identity_check' and e['payload'].get('data', {}).get('boundary') == 'after']
    times = [j['transport_completion']['elapsed_seconds'] for j in jobs if j.get('availability') == 'available' and j['transport_completion']['elapsed_seconds'] is not None]
    return {'analysis_version': VERSION, 'validator_sha256': validator_hash,
            'input_hashes': {n: {'bytes': len(v), 'sha256': sha(v)} for n, v in members.items()},
            'summary': {'jobs': len(jobs), 'cards': len(cards), 'original_outcomes': dict(Counter(j['original_status'] for j in jobs)),
                'schema_passes': sum(j.get('schema', {}).get('status') == 'pass' for j in jobs),
                'complete_responses': sum(j.get('transport_completion', {}).get('status') == 'complete' for j in jobs)},
            'runtime': {'observed_gpu_path': 'observed' if after and all(d.get('gpu_execution', {}).get('status') == 'model_gpu_memory_observed' for d in after) else 'unknown',
                'post_response_observations': len(after), 'observed_vram_bytes': sorted({d['gpu_execution']['size_vram'] for d in after if 'size_vram' in d.get('gpu_execution', {})}),
                'all_completed_within_recorded_deadline': all(j.get('transport_completion', {}).get('within_recorded_deadline') is True for j in jobs) if jobs else None,
                'transport_seconds': {'minimum': min(times), 'maximum': max(times), 'median': statistics.median(times), 'sum': sum(times)} if times else None,
                'original_status': result.get('status'), 'original_live_fit': result.get('live_fit', 'unknown'),
                'usefulness': 'NOT_EVALUATED', 'causal_faithfulness': 'NOT_EVALUATED',
                'limitations': 'Observed run only. Not all-GPU operation, end-to-end notebook timing, independent tokenizer attestation, or future deployment qualification.'},
            'accounting': {k: accounting[k] for k in ('invocation', 'family', 'predecessor') if k in accounting},
            'jobs': jobs}


def anchor(value): return 'e-'+sha(value.encode())[:24]


def render_html(analysis, members):
    """Static, self-contained view with in-document resolvable evidence anchors."""
    esc = lambda x: escape(str(x), quote=True)
    pretty = lambda x: '<pre>'+esc(json.dumps(x, indent=2, ensure_ascii=False))+'</pre>'
    def link(key, label): return '<a href="#'+anchor(key)+'">'+esc(label)+'</a>'
    gpu_records = []
    for name, raw in members.items():
        if name.endswith('gpu-backend.json'):
            gpu_records.append({'member': name, 'record': decode(raw)})
        if name.endswith(('server.log', 'server.log.excerpt.txt')):
            lines = [line for line in raw.decode('utf-8', errors='replace').splitlines()
                     if 'offloaded ' in line and ' layers to GPU' in line or 'inference compute' in line]
            gpu_records.append({'member': name, 'bounded_log_excerpts': lines})
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>R1 offline explanation review</title>',
             '<style>body{font:16px/1.55 system-ui;max-width:1150px;margin:40px auto;padding:0 24px;color:#172b3a;background:#fafbfc}h1,h2,h3{line-height:1.2}article,section{background:white;border:1px solid #ccd6df;padding:20px;margin:20px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 monospace;background:#f1f4f7;padding:12px}blockquote{white-space:pre-wrap;border-left:4px solid #98713a;padding:12px}summary{cursor:pointer;font-weight:650}a{color:#135da0;overflow-wrap:anywhere}.adverse{border-left:5px solid #b34636;padding-left:12px}.note{background:#fff3d7;padding:12px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccd6df;padding:8px;text-align:left}code{overflow-wrap:anywhere}</style>',
             '<h1>R1 offline explanation review</h1><p>Host-owned evidence is primary. Experimental model prose remains unverified. This report performs no scientific search or model call.</p>',
             '<section><h2>Runtime, accounting and limits</h2>'+pretty(analysis['summary'])+pretty(analysis['runtime'])+pretty(analysis['accounting'])+
             '<details><summary>Observed GPU backend and offload log evidence</summary>'+pretty(gpu_records or {'status': 'unknown', 'reason': 'GPU logs not supplied'})+'</details>'+
             '<p>R1 and predecessor allowances remain spent. The observed successful GPU run does not establish explanation correctness, usefulness or causal faithfulness. Lexical rejection is not proof of fabrication. Historical statuses and reasons are unchanged.</p></section>']
    cards = [(n, decode(v)) for n, v in members.items() if '/deterministic/' in '/'+n and n.endswith('.json')]
    parts.append('<nav><h2>Nine historical decisions</h2><ul>'+''.join('<li>'+link(c['attempt_id'], c['attempt_id']+' — '+c['outcome'])+'</li>' for _, c in cards)+'</ul></nav>')
    rendered = set()
    def fact_html(fid, fact, provenance, mandatory=False):
        if fid in rendered:
            return '<p>'+link(fid, fid+' — see the exact fact above')+'</p>'
        rendered.add(fid)
        return '<div id="'+anchor(fid)+'"'+(' class="adverse"' if mandatory else '')+'><h4>'+esc(fid)+(' — mandatory' if mandatory else '')+'</h4><p>'+esc(fact['statement'])+'</p>'+pretty(fact['value'])+'<p>Local record: '+esc(provenance)+'</p><details><summary>Claim type and recorded provenance</summary>'+pretty({k:v for k,v in fact.items() if k not in ('statement','value')})+'<p>Upstream archive references are recorded provenance; omitted upstream bytes are not independently rechecked here.</p></details></div>'
    for name, card in cards:
        parts.append('<article id="'+anchor(card['attempt_id'])+'"><h2>'+esc(card['attempt_id'])+' — '+esc(card['outcome'])+'</h2>')
        if card['outcome'] == 'repeated_focus_same_parent':
            parts.append('<p class="note">Prior-assessment reuse, not a fresh scan. Current generated/assessed counts are zero. The earlier focus record is a historical reference, not a semantic cache hit or a newly generated focus explanation.</p>')
        for question, fids in card['sections'].items():
            parts.append('<h3>'+esc(question)+'</h3>')
            for fid in fids:
                parts.append(fact_html(fid, card['facts'][fid], name+' /facts/'+fid, fid in card['mandatory_fact_ids']))
        for fid in card['mandatory_fact_ids']:
            if fid not in rendered: parts.append(fact_html(fid, card['facts'][fid], name+' /facts/'+fid, True))
        parts.append('<details><summary>Coverage, origins, closure and focus provenance</summary>'+pretty({k: card.get(k) for k in ('coverage','origins','closure','binding','focus_history_context')})+'</details></article>')
    parts.append('<h2>Seventeen original jobs and separate diagnostic dimensions</h2><table><tr><th>Job</th><th>Original status</th><th>Original reason</th><th>Bounded review finding</th></tr>')
    for job in analysis['jobs']:
        notes = job['semantic_review']['annotations']
        parts.append('<tr><td>'+link(job['job_id'],job['job_id'])+'</td><td>'+esc(job['original_status'])+'</td><td>'+esc(job['original_reason'] if job['original_reason_present'] else '(absent in original)')+'</td><td>'+esc('; '.join(n['finding'] for n in notes) or 'unknown; no annotation supplied')+'</td></tr>')
    parts.append('</table>')
    for job in analysis['jobs']:
        parts.append('<section id="'+anchor(job['job_id'])+'"><h3>'+esc(job['job_id'])+' — original '+esc(job['original_status'])+'</h3>')
        parts.append('<p>Original reason: '+esc(job['original_reason'] if job['original_reason_present'] else '(absent in original)')+'</p>')
        for note in job['semantic_review']['annotations']:
            parts.append('<div class="note"><strong>Separate bounded review: '+esc(note['finding'])+'</strong><p>'+esc(note['assessment'])+'</p><p>Provenance: review/CLAIM_REVIEW.json; assistant source comparison, not a replacement validator or global semantic approval.</p></div>')
        if job.get('snapshot_queries'):
            query = job['snapshot_queries']
            parts.append('<h4>Host-owned proposal-visible snapshot queries</h4>')
            for comp in query.get('focus_history', {}).get('comparisons', []):
                if comp.get('added') or comp.get('removed'):
                    parts.append('<p>Focus change: '+esc(', '.join(comp['removed']))+' → '+esc(', '.join(comp['added']))+'</p>')
            parts.append(pretty(query))
        if job.get('availability') != 'available':
            parts.append(pretty(job)+'</section>'); continue
        parts.append('<details><summary>Layered diagnostics and exact lexical spans</summary>'+pretty({k: job[k] for k in ('transport_completion','schema','namespace_identifier_size','lexical_policy','historical_replay')})+'</details>')
        request = decode(members[job['request_member']]); envelope = decode(members[job['response_member']]); value = decode(envelope['response'])
        parts.append('<details class="experimental"><summary>Experimental audit — escaped, unedited model narratives</summary><p>Not authoritative; not original model reasoning. Original response hash '+esc(job['response_sha256'])+'.</p>')
        parts.append('<p>Global selected facts (not paragraph support): '+', '.join(link(x,x) for x in value['selected_fact_ids'])+'</p>')
        for i, item in enumerate(value['interpretations']):
            parts.append('<h4>'+esc(item['kind'])+' — $.interpretations['+str(i)+']</h4><blockquote>'+esc(item['text'])+'</blockquote>'+pretty({'entity_ids': item['entity_ids'], 'service_ids': item['service_ids']})+'<p>Paragraph references: '+(', '.join(link(x,x) if x in request['facts'] else esc(x)+' (unknown)' for x in item['fact_ids']) or 'unknown — no paragraph references')+'</p>'+pretty(job['paragraphs'][i]))
        parts.append('<details><summary>Unedited response string</summary><pre>'+esc(envelope['response'])+'</pre></details></details>')
        needed = set(value['selected_fact_ids']) | {f for item in value['interpretations'] for f in item['fact_ids']}
        for fid in sorted(needed):
            if fid not in rendered and fid in request['facts']:
                parts.append(fact_html(fid, request['facts'][fid], job['request_member']+' /facts/'+fid))
        parts.append('</section>')
    parts.append('<section><h2>Input identity and evidence locations</h2><p>Exact local member paths and hashes follow. Raw upstream records absent from this subset remain unknown beyond their preserved recorded provenance. See SOURCE_PROVENANCE.json in the compact delivery for omitted-byte mappings.</p>'+pretty(analysis['input_hashes'])+'</section></html>')
    return '\n'.join(parts).encode('utf-8')


def derived_payload(members):
    analysis = analyze_members(members)
    return {'OFFLINE_DIAGNOSTICS.json': encoded(analysis),
            'EXPLANATION_REVIEW.html': render_html(analysis, members)}
