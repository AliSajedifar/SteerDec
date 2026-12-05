"""Explicit offline commands only; no live R2 dispatch entry."""
import argparse
from contextlib import contextmanager, ExitStack
from pathlib import Path
from unittest.mock import patch
from va.common import read,raw,sha,require,exact


@contextmanager
def offline_only():
    """Fail closed at side-effect and scientific entry points, including aliases."""
    import subprocess
    import socket
    import sys
    from va import receiver,external_eval
    from b6_q25_rc1 import adapter
    from r2_pair.runtime_support import runtime,admission
    from steerdec import verifier_refinement,weighted_pilot,weighted_episode_protocol,v3_focus,v3_engine,weighted_assessment_p1
    def forbidden(*args,**kwargs):
        raise RuntimeError('MAINTENANCE_OFFLINE_FORBIDDEN_ENTRY')
    targets=[(subprocess,n) for n in ('run','Popen')]+[(socket,'socket'),(receiver,'invoke'),
        (external_eval,'measure'),(adapter,'provider'),(runtime,'Resources'),(admission,'admit_gpu'),
        (verifier_refinement,'run'),(weighted_pilot,'scan_focus'),(weighted_pilot,'confirm'),
        (weighted_episode_protocol,'evaluate'),(weighted_assessment_p1,'scan_focus'),(v3_focus,'focused_operations'),(v3_engine,'select_best')]
    functions={getattr(module,name) for module,name in targets}
    # Existing from-import aliases must also fail closed.
    aliases=[]
    for name,module in list(sys.modules.items()):
        if module and name.startswith(('steerdec.','va.','r2_pair.','b6_q25_rc1.')):
            for key,value in list(vars(module).items()):
                if callable(value) and any(value is f for f in functions):aliases.append((module,key))
    with ExitStack() as stack:
        for module,name in dict.fromkeys(targets+aliases):stack.enter_context(patch.object(module,name,forbidden))
        yield


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='command',required=True)
    register=sub.add_parser('register',help='Authenticate an existing sealed delivery, without a bind')
    for flag in ('archive','archive-sha256','subject','cell','descriptor','output'):register.add_argument('--'+flag,required=True)
    prepare=sub.add_parser('prepare',help='Existing loader/fresh-state qualification only')
    prepare.add_argument('--registration',required=True);prepare.add_argument('--output',required=True)
    report=sub.add_parser('report',help='Render authenticated saved endpoint records only')
    report.add_argument('--records',required=True);report.add_argument('--records-sha256',required=True);report.add_argument('--output',required=True)
    inspect=sub.add_parser('inspect',help='Read saved baseline status and both diagnostics layouts')
    inspect.add_argument('--work',required=True)
    args=ap.parse_args(argv)
    with offline_only():
        if args.command=='register':
            from .sealed_b6 import register
            result=register(args.archive,args.archive_sha256,args.subject,args.cell,args.descriptor,args.output)
        elif args.command=='prepare':
            from .sealed_b6 import prepare,qualify
            _,root=prepare(args.registration,args.output)
            result=qualify(root)
        elif args.command=='report':
            path=Path(args.records);require(sha(path.read_bytes())==args.records_sha256,'SAVED_ENDPOINT_RECORDS_HASH')
            from .report import saved_external_endpoints
            from .external_report import evaluator_closure
            records=read(path)
            for record in records:require(record['closure']==evaluator_closure(),'SAVED_REPORT_CLOSURE')
            result=saved_external_endpoints(records);csv=result.pop('external_csv')
            root=Path(args.output);root.mkdir(parents=True,exist_ok=False)
            exact(root/'EXTERNAL_ENDPOINTS.json',result)
            (root/'EXTERNAL_ENDPOINTS.csv').write_bytes(csv)
            result=dict(version=result['version'],rows=len(result['rows']),path=str(root),evaluator_calls=0)
        else:
            from b6_q25_rc1.occupied31_runner import inspect
            result=inspect(args.work)
    print(raw(result).decode(),end='')


if __name__=='__main__':main()
