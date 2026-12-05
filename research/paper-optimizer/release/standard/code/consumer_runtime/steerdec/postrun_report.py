"""CPU-only report from a verified archival capture; no episode/model imports."""
import argparse
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from .pilot_runtime import canonical_json, fingerprint
from .postrun_evaluation import VERSION, CLAIM, METRICS, freeze_view, evaluate_project, import_external


def implementation_identity():
    root = Path(__file__).parent
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
            for name in ('pilot_replication.py', 'postrun_evaluation.py', 'postrun_report.py')}


def compute(capture_record, input_root, *, enabled=True):
    capture = capture_record['capture']
    if capture['schema'] != 'postrun-verified-capture-v1' or fingerprint(capture) != capture_record['sha256']:
        raise ValueError('capture_integrity')
    results, views = {}, {}
    for project, p in capture['projects'].items():
        reference = p['preparation_reference']
        metadata = None
        if reference is not None:
            path = Path(input_root) / reference['path'] / 'preparation.json'
            # Absence is explicit N/A, never a search for a substitute preparation.
            if path.is_file():
                raw = path.read_bytes()
                expected = p['preparation_manifest']['files']['preparation.json']
                if hashlib.sha256(raw).hexdigest() != expected:
                    raise ValueError('verified_preparation_bytes_changed:' + project)
                metadata = json.loads(raw)
                if metadata['preparation_id'] != p['preparation_id'] or metadata['config'] != p['configuration']:
                    raise ValueError('captured_preparation_binding:' + project)
        view = freeze_view(p['preparation_id'], p['configuration'], metadata, implementation_identity())
        views[project] = view
        before = fingerprint(None if metadata is None else metadata['text'])
        results[project] = evaluate_project(view, p, enabled=enabled)
        if before != fingerprint(None if metadata is None else metadata['text']):
            raise ValueError('observation_mutation')
        results[project]['raw_observations_before_sha256'] = before
        results[project]['raw_observations_after_sha256'] = before
    return {'version': VERSION, 'claim': CLAIM, 'capture_sha256': capture_record['sha256'],
        'projects': results, 'work': {'unique_confirmed_states': sum(len(r['rows']) for r in results.values()),
        'call_adapter_parses': len(results), 'live_calls': 0, 'architecture_commits': 0,
        'candidate_scans': 0, 'preparation_or_fitting': 0}}, views


def display(metric):
    return format(metric['value'], '.15g') if metric['status'] == 'available' else 'N/A (' + metric['status'] + ')'


def write_reports(result, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    (root / 'RESULTS.json').write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    fields = ['project', 'state', 'initializer', 'N', 'K', 'membership_profile', 'Q', *METRICS,
              *[m + '_status' for m in METRICS], 'call_coverage', 'confirmed_revision', 'state_id', 'view_id', 'status']
    lines = ['# Post-run development evaluation', '', CLAIM, '',
        'Headline final = LAST durable confirmed state. Q is optimized; SM/ICP/IFN/NED are display-only.',
        'These limited diagnostics do not establish general architecture improvement or an executable microservice migration.', '']
    coverage_lines = ['# Frozen call-evidence coverage', '', 'Recorded qualified resolution fractions are not recall. '
        'Unqualified call counts are unknown. The adapter is not official-parser-equivalent.', '']
    table_fields = ['state/method', 'initializer', 'N', 'K', 'membership', 'Q optimized', 'SM ↑', 'ICP ↓', 'IFN ↓', 'NED ↓', 'calls resolved/qualified', 'revision', 'status']
    all_rows, primary = [], []
    for name, p in result['projects'].items():
        coverage = p['coverage']
        cov = str(coverage['resolved_call_count']) + '/' + str(coverage['call_observation_count'])
        base, final = p['rows'][0], p['rows'][-1]
        delta = {'label': 'raw delta', 'revision': None, 'state_id': None, 'view_id': p['view_id'],
                 'Q': str(Fraction(final['Q']) - Fraction(base['Q'])), **p['delta']}
        def csv_row(r):
            return {'project': name, 'state': r['label'], 'initializer': p['initializer'], 'N': p['N'], 'K': p['K'],
                'membership_profile': 'disjoint', 'Q': r['Q'], **{m: r[m]['value'] for m in METRICS},
                **{m + '_status': r[m]['status'] for m in METRICS}, 'call_coverage': cov,
                'confirmed_revision': r['revision'], 'state_id': r['state_id'], 'view_id': p['view_id'],
                'status': 'derived_delta' if r is delta else ('confirmed' if r['validity'] == 'valid' else 'invalid_display_state')}
        def table(r):
            status = 'derived delta' if r is delta else 'confirmed; metric availability shown per cell'
            return '| ' + ' | '.join(str(x) for x in [r['label'], p['initializer'], p['N'], p['K'], 'disjoint',
                r['Q'], *[display(r[m]) for m in METRICS], cov, r['revision'], status]) + ' |'
        lines += ['## ' + name, '', '| ' + ' | '.join(table_fields) + ' |', '| ' + ' | '.join(['---'] * len(table_fields)) + ' |',
                  table(base), table(final), table(delta), '', 'Every confirmed state:', '',
                  '| ' + ' | '.join(table_fields) + ' |', '| ' + ' | '.join(['---'] * len(table_fields)) + ' |',
                  *[table(r) for r in p['rows']], '',
                  'Attempts: ' + '; '.join(str(a['attempt']) + ': ' + a['outcome'] + ' → P' + str(a['revision']) for a in p['attempts'][1:]), '']
        all_rows += [csv_row(r) for r in p['rows']]
        primary += [csv_row(r) for r in (base, final, delta)]
        coverage_lines += ['## ' + name, '', f"Parsed files {coverage['parsed_files']} / inventoried {coverage['inventoried_files']}; eligible top-level entities {p['N']}.",
            f"Qualified {coverage['call_observation_count']}; resolved internal {coverage['resolved_call_count']}; unresolved {coverage['ignored_unresolved_count']}; external {coverage['ignored_external_count']}; ambiguous {coverage['ignored_ambiguous_count']}; constructors excluded {coverage['ignored_constructor_count']}.",
            'Resolved-call isolates: ' + str(None if coverage['resolved_call_isolates'] is None else len(coverage['resolved_call_isolates'])) + '.',
            'Changed entities and incident resolved observations: ' + canonical_json(coverage['affected_entities_by_revision']), '',
            'Canonical unresolved receiver examples:', '', '```json', json.dumps(coverage['unresolved_examples'], indent=2), '```', '']
    for filename, rows in (('ALL_CONFIRMED.csv', all_rows), ('P0_LAST_DELTA.csv', primary)):
        with (root / filename).open('x', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    with (root / 'ATTEMPTS.csv').open('x', encoding='utf-8', newline='') as stream:
        fields = ['project', 'attempt', 'outcome', 'revision', 'state_id', 'Q', *METRICS]
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for project, p in result['projects'].items():
            for a in p['attempts']:
                writer.writerow({'project': project, **{k: a[k] for k in fields if k != 'project' and k not in METRICS},
                    **{m: a[m]['value'] for m in METRICS}})
    (root / 'REPORT.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (root / 'COVERAGE.md').write_text('\n'.join(coverage_lines) + '\n', encoding='utf-8')


def plot_attempts(result, target):
    """Optional standard plotting dependency; no new metric evaluation."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    projects = list(result['projects'])
    fig, axes = plt.subplots(5, len(projects), figsize=(14, 13), squeeze=False)
    for col, name in enumerate(projects):
        attempts = result['projects'][name]['attempts']
        for row, metric in enumerate(('Q', *METRICS)):
            ax = axes[row][col]
            values = [float(Fraction(a['Q'])) if metric == 'Q' else a[metric]['value'] for a in attempts]
            ax.plot([a['attempt'] for a in attempts], [float('nan') if v is None else v for v in values], marker='o')
            for a, value in zip(attempts, values):
                if a['attempt'] and a['outcome'] != 'committed' and value is not None:
                    ax.plot(a['attempt'], value, 'rx', markersize=12)
            ax.set_xticks([a['attempt'] for a in attempts]); ax.set_xlabel('Attempt (0 = P0)')
            ax.set_ylabel(metric); ax.ticklabel_format(axis='y', style='plain', useOffset=False)
            ax.grid(alpha=.25)
            if row == 0:
                ax.set_title(name)
    fig.suptitle(CLAIM + '\nLast confirmed states retained after no-positive attempts (red ×). No best-of-metric selection.')
    fig.tight_layout(rect=(0, 0, 1, .95)); fig.savefig(target); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', required=True)
    parser.add_argument('--input-root', required=True, help='Root used by the capture manifest, no recursive discovery')
    parser.add_argument('--output', required=True)
    parser.add_argument('--plot', action='store_true')
    parser.add_argument('--external', help='Optional exact comparison-spec JSON; no fitting or discovery')
    args = parser.parse_args()
    record = json.loads(Path(args.capture).read_text(encoding='utf-8'))
    result, views = compute(record, args.input_root)
    if args.external:
        path = Path(args.external)
        specs = json.loads(path.read_text(encoding='utf-8'))
        result['external_comparisons'] = [import_external(views[s['project']],
            json.loads((path.parent / s['manifest']).read_text(encoding='utf-8')),
            (path.parent / s['output']).read_bytes(), (path.parent / s['run_record']).read_bytes()) for s in specs]
    write_reports(result, args.output)
    if args.plot:
        plot_attempts(result, Path(args.output) / 'ATTEMPTS.png')
    print(json.dumps({'output': args.output, 'work': result['work']}))


if __name__ == '__main__':
    main()
