"""Workflow v2 completion, reporting and explicit production-reader dispatch."""
from pathlib import Path
import argparse, json, sys, os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[name] = '1'
from bundle_runtime import standard, verify, read
from submission import add_inputs, submission


def main():
    p=argparse.ArgumentParser(description=__doc__, allow_abbrev=False); sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('pre-maker', allow_abbrev=False);q.add_argument('--descriptor',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
    add_inputs(q);q.add_argument('--source-root',type=Path)
    q.add_argument('--cache',type=Path);q.add_argument('--provider-data',type=Path);q.add_argument('--config',type=Path)
    q=sub.add_parser('finalize');q.add_argument('--from-state',type=Path,required=True)
    q=sub.add_parser('observe');q.add_argument('--from-state',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
    q.add_argument('--calls-file',type=Path,help='Optional exact copy of the already authenticated native CALLS member; never establishes ownership')
    q=sub.add_parser('maker-parent')
    for arg in ('descriptor','baseline','out'):q.add_argument('--'+arg,type=Path,required=True)
    q.add_argument('--baseline-run-id',required=True)
    for mode in ('run-state','apply-intent'):
        q=sub.add_parser(mode, allow_abbrev=False)
        for arg in ('from-state','out','cache'):q.add_argument('--'+arg,type=Path,required=True)
        if mode=='apply-intent':q.add_argument('--intent-file',type=Path,required=True)
    for mode in ('export-composite','ordinary-report'):
        q=sub.add_parser(mode, allow_abbrev=False)
        q.add_argument('--composite',type=Path,required=True);q.add_argument('--producer',choices=('production','small_n','production_v1','previous_production'),required=True)
        q.add_argument('--out',type=Path,required=True)
        if mode=='export-composite':
            q.add_argument('--receipt',type=Path,required=True);q.add_argument('--admission',type=Path,required=True)
    args=p.parse_args()
    if args.command=='pre-maker':request=submission(p,args)
    if args.command!='ordinary-report':root=standard()
    import finalize, handoff
    if args.command=='pre-maker':
        feature=verify('pre_maker');sys.path.insert(0,str(feature/'implementation'))
        import no_intent
        args.config=args.config or root/'metadata/METHOD_CONFIG.json';args.provider_data=args.provider_data or root/'code'
        answer=no_intent.execute(args,**request)
    elif args.command=='finalize':answer=finalize.finalize(args.from_state)
    elif args.command=='observe':
        import observations
        answer=observations.publish(args.from_state,args.out,calls_hint=args.calls_file)
    elif args.command=='maker-parent':answer=handoff.maker_parent(args.descriptor,args.baseline,args.out,args.baseline_run_id)
    elif args.command=='run-state':answer=finalize.run_state(args.from_state,args.out,args.cache)
    elif args.command=='apply-intent':answer=finalize.apply_intent(args.from_state,args.intent_file,args.out,args.cache)
    elif args.command=='export-composite':answer=handoff.export_composite(args.composite,args.producer,args.out,args.receipt,args.admission)
    else:answer=handoff.ordinary_report(args.composite,args.producer,args.out)
    print(json.dumps(answer,sort_keys=True,default=str),flush=True)
    if args.command in ('run-state', 'apply-intent'):
        from workflow_applicability import native_exit_code
        return native_exit_code(answer)
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps(dict(status=getattr(exc,'status','FAILED'),detail=str(exc),evidence=getattr(exc,'evidence',None))),file=sys.stderr,flush=True)
        raise SystemExit(1)
