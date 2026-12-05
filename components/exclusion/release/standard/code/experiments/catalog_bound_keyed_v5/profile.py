"""Pinned previously qualified 14B profile; exact stateless ChatML generate."""
from pathlib import Path
from .contract import decode,require
ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/'v5_assets'
PROFILE=decode((ASSETS/'PROFILE.json').read_bytes())
def payload(system,prompt,schema):
    return dict(model=PROFILE['model'],system=system,prompt=prompt,format=schema,
        stream=False,truncate=False,shift=False,keep_alive='30m',options=PROFILE['options'])
def template(req):
    require(req==payload(req['system'],req['prompt'],req['format']),'EXACT_SINGLE14B_REQUEST')
    t=PROFILE['template']
    return t['prefix']+req['system']+t['between']+req['prompt']+t['suffix']
