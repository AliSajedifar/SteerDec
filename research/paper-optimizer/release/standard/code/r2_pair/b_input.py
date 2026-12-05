"""Descriptor data-only preflight; no authored partition dependency."""
def main():
    import argparse,json
    from pathlib import Path
    from va.receiver import admit
    p=argparse.ArgumentParser()
    p.add_argument('--descriptor',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--runtime-root',type=Path)
    a=p.parse_args();print(json.dumps(admit(a.descriptor,a.output,runtime_root=a.runtime_root)))
if __name__=='__main__':main()
