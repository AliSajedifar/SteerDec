"""Owner-only Linux entry, invoked in an isolated dependency environment."""
import argparse,json,sys
from pathlib import Path
from .host import hosted_run

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--root',required=True)
    p.add_argument('--output',required=True);p.add_argument('--runtime',required=True);p.add_argument('--resume',action='store_true')
    a=p.parse_args();result=hosted_run(a.input,a.root,a.output,local_runtime=a.runtime,resume=a.resume)
    Path(a.output,'OWNER_RESULT.json').write_text(json.dumps(result),encoding='utf-8');print(json.dumps(result,indent=2),flush=True)
if __name__=='__main__':main()
