"""Explicit opt-in derivative; checks its complete source manifest before use."""
from pathlib import Path
import argparse
import hashlib
import json
import runpy
import sys

ROOT = Path(__file__).resolve().parent


def checked_release():
    binding = json.loads((ROOT/'WORKING_ROUTE.json').read_bytes())
    release = (ROOT/binding['release_root']).resolve()
    marker = release/'metadata/RELEASE_IDENTITIES.json'
    if hashlib.sha256(marker.read_bytes()).hexdigest() != binding['manifest_sha256']:
        raise ValueError('DERIVATIVE_MANIFEST_BINDING')
    for name, expected in json.loads(marker.read_bytes())['files'].items():
        path = (release/name).resolve()
        if not path.is_relative_to(release) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('DERIVATIVE_SOURCE_BINDING:' + name)
    return release, binding


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inspect-binding', action='store_true')
    parser.add_argument('--route', choices=('partition', 'intent', 'usage'))
    parser.add_argument('--max-transfer-arity', type=int, choices=(3,4,5,6), default=3)
    parser.add_argument('--budget-profile', choices=('F6_BUDGET_2X_H10_V1',))
    args, rest = parser.parse_known_args()
    release, binding = checked_release()
    if args.inspect_binding:
        if rest or args.route:
            parser.error('--inspect-binding is standalone')
        print(json.dumps(dict(binding, absolute_release=str(release)), sort_keys=True))
        return
    if args.route is None: args.route = 'partition'
    if rest and rest[0] == '--':
        rest = rest[1:]
    sys.path[:0] = [str(release/'implementation'), str(release/'code')]
    if args.route == 'usage':
        report = argparse.ArgumentParser(description='Read saved observations into a new immutable file; never evaluate metrics.')
        report.add_argument('--run-root', type=Path, required=True)
        report.add_argument('--descriptor', type=Path)
        report.add_argument('--baseline-run-id', default='current_monolith')
        report.add_argument('--output', type=Path, required=True)
        opts = report.parse_args(rest)
        if opts.output.exists():
            raise ValueError('NEW_REPORT_PATH_REQUIRED')
        from single_report import usage
        value = usage(opts.run_root, descriptor=opts.descriptor, baseline_run_id=opts.baseline_run_id)
        opts.output.parent.mkdir(parents=True, exist_ok=True)
        with opts.output.open('x', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        print(json.dumps(dict(status='SAVED_USAGE_WRITTEN', path=str(opts.output.resolve()), model_calls=0)))
    else:
        entry = release/'implementation/optimizer_source.py'
        route = 'optimizer_partition' if args.route == 'partition' else 'user_intent_adapter'
        profile = ['--max-transfer-arity', str(args.max_transfer_arity)]
        if args.budget_profile: profile += ['--budget-profile', args.budget_profile]
        sys.argv = [str(entry), '--source-policy', 'packed', '--route', route, *profile, '--', *rest]
        runpy.run_path(str(entry), run_name='__main__')


if __name__ == '__main__':
    main()
