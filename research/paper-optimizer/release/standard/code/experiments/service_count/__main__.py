"""Dry preparation/validation, explicitly authorized execution, and bank reading."""
from pathlib import Path
import argparse,json
from steerdec.weighted_pair_export import raw_json
from experiments.focus_k.resources import pinned_existing_runtime
from .spec import prepare,validate_plan
from .runner import run_or_resume
from .report import read_bank

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    for name in ('prepare','validate','analyze','run-or-resume'):
        s=sub.add_parser(name);s.add_argument('input')
        if name in ('prepare','analyze','run-or-resume'):s.add_argument('--output',required=True)
        if name=='run-or-resume':
            s.add_argument('--root',required=True);s.add_argument('--authorization');s.add_argument('--resources')
    a=p.parse_args();path=Path(a.input)
    if a.command=='analyze':result=read_bank(path)
    else:
        value=json.loads(path.read_bytes())
        if a.command=='prepare':result=prepare(value,path.parent)
        elif a.command=='validate':validate_plan(value);result=dict(status='VALID',run_id=value['run_id'],totals=value['totals'])
        else:
            result=run_or_resume(value,a.root,a.output,authorization=json.loads(Path(a.authorization).read_bytes()) if a.authorization else None,
                resources=pinned_existing_runtime(json.loads(Path(a.resources).read_bytes())) if a.resources else None)
    if a.command in ('prepare','analyze'):
        target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as f:f.write(raw_json(result))
    print(json.dumps(result if a.command=='validate' else {'status':'COMPLETE','output':a.output},indent=2))
if __name__=='__main__':main()
