"""python -m experiments.focus_k: prepare, validate, run-or-resume, analyze."""
import argparse, json, zipfile
from pathlib import Path
from steerdec.lexical_ablation_spec import read
from steerdec.weighted_pair_export import raw_json
from .spec import prepare, validate_plan
from .runner import exact, run_or_resume
from .analysis import analyze

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('prepare-project');q.add_argument('prepared',type=Path);q.add_argument('--project');q.add_argument('--output',type=Path,required=True)
    q=sub.add_parser('prepare');q.add_argument('spec',type=Path);q.add_argument('--output',type=Path,required=True)
    q=sub.add_parser('validate');q.add_argument('plan',type=Path)
    q=sub.add_parser('run-or-resume');q.add_argument('plan',type=Path);q.add_argument('--root',type=Path)
    q.add_argument('--output',type=Path,required=True);q.add_argument('--authorization',type=Path)
    q.add_argument('--resources',type=Path,help='Pinned preprovisioned runtime configuration; no setup/install')
    q=sub.add_parser('analyze');q.add_argument('endpoints',type=Path);q.add_argument('--baseline-k',type=int,default=6)
    q.add_argument('--output',type=Path,required=True);q.add_argument('--explicit-cross-phase',action='store_true')
    a=p.parse_args(argv)
    if a.command=='prepare-project':
        from .projects import load_prepared
        from steerdec.weighted_pair_export import sha
        result=load_prepared(read(a.prepared),project=a.project).value
        a.output.parent.mkdir(parents=True,exist_ok=True);exact(a.output,raw_json(result))
        print(json.dumps(dict(id=result['id'],prepared=dict(path=str(a.output.resolve()),sha256=sha(a.output.read_bytes())),
            original_P0_id=result['original_P0_id'],metric_view_id=result['metric_view']['evaluation_view_id'],formula_profile=result['metric_view']['formula_profile']),indent=2));return
    elif a.command=='prepare': result=prepare(read(a.spec),a.spec.parent);a.output.parent.mkdir(parents=True,exist_ok=True);exact(a.output,raw_json(result))
    elif a.command=='validate': result=validate_plan(read(a.plan));print(json.dumps(dict(status='VALID_NONLIVE_PLAN',run_id=result['run_id'],totals=result['totals'])));return
    elif a.command=='run-or-resume':
        plan=validate_plan(read(a.plan));factory=None
        if a.resources:
            from .resources import pinned_existing_runtime
            factory=pinned_existing_runtime(read(a.resources))
        root=a.root or Path(plan['spec']['output_root'])/plan['run_id']
        result=run_or_resume(plan,root,a.output,resources=factory,authorization=read(a.authorization) if a.authorization else None)
        print(json.dumps(result['report']));return
    else:
        if a.endpoints.suffix=='.zip':
            with zipfile.ZipFile(a.endpoints) as z: value=json.loads(z.read('ANALYSIS.json'))
        else: value=read(a.endpoints)
        result=analyze(value['arms'],a.baseline_k,allow_cross_phase=a.explicit_cross_phase)
        a.output.parent.mkdir(parents=True,exist_ok=True);exact(a.output,raw_json(result))
    print(str(a.output.resolve()))

if __name__=='__main__': main()
