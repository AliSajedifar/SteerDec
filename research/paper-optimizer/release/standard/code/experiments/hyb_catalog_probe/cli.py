"""Owner-only entry; no scientific execution on import."""
import argparse,json
from pathlib import Path
from .host import hosted_run

def main():
    p=argparse.ArgumentParser()
    for name in ('input','root','output','runtime'):p.add_argument('--'+name,required=True)
    p.add_argument('--resume',action='store_true');a=p.parse_args()
    result=hosted_run(a.input,a.root,a.output,local_runtime=a.runtime,resume=a.resume)
    Path(a.output,'OWNER_RESULT.json').write_text(json.dumps(result),encoding='utf-8');print(json.dumps(result,indent=2),flush=True)
if __name__=='__main__':main()
