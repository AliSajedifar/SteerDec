"""Explicit candidate edition. Frozen parent CLIs remain the rollback/resume route."""
from pathlib import Path
import argparse,runpy,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'implementation'),str(ROOT/'code')]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-policy',required=True,choices=['exact','packed'])
    p.add_argument('--route',required=True,choices=['single_input', 'optimizer_partition', 'user_intent_adapter'])
    p.add_argument('--experimental-focus-size',type=int,choices=[5,6,7,8])
    p.add_argument('--experimental-budget-profile',choices=['B1','B2'])
    args,rest=p.parse_known_args()
    from steerdec.search_profile import SearchProfile,scope,binding
    if (args.experimental_focus_size is None)!=(args.experimental_budget_profile is None):raise ValueError('BOTH_PROFILE_OPTIONS_REQUIRED')
    profile=None if args.experimental_focus_size is None else SearchProfile(args.experimental_focus_size,args.experimental_budget_profile)
    if profile is not None and (args.route!='optimizer_partition' or args.source_policy!='packed'):raise ValueError('EXPERIMENT_REQUIRES_STANDARD_PACKED_ROUTE')
    if rest and rest[0]=='--': rest=rest[1:]
    from va.request_contract import policy_scope
    with scope(profile),policy_scope(args.source_policy):
        if any(x in ('--o','--ou') for x in rest):raise ValueError('USE_EXPLICIT_OUT_OPTION')
        outputs=[rest[i+1] for i,x in enumerate(rest) if x=='--out']+[x.split('=',1)[1] for x in rest if x.startswith('--out=')]
        if len(outputs)>1:raise ValueError('ONE_EXPLICIT_OUTPUT_NAMESPACE')
        if outputs:
            from global_k54.common import exact
            from va.request_contract import selected_revision
            out=Path(outputs[0]).resolve()
            marker=out.with_name(out.name+'.optimizer-source-policy.json')
            import json
            declaration=dict(revision=selected_revision(),namespace=str(out),route=args.route)
            if profile is not None:declaration['search_profile']=binding()
            if marker.exists():
                if json.loads(marker.read_bytes())!=declaration:raise ValueError('CROSS_POLICY_NAMESPACE_REUSE')
            else:
                if out.exists():raise ValueError('UNBOUND_EXISTING_NAMESPACE')
                exact(marker,declaration)
        sys.argv=[args.route+'.py',*rest]
        runpy.run_path(str(ROOT/'implementation'/(args.route+'.py')),run_name='__main__')
if __name__=='__main__':main()
