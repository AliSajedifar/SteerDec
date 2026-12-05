"""Immutable controls imported from a verified offline audit, never rebuilt implicitly."""
import argparse
import gzip
import inspect
from pathlib import Path

from .v3_journal import _decode, implementation_record
from .v3_turbomq import canonical_json, fingerprint
from .v3_focus_bundle import file_hash, verify_bundle, load_context, load_reference
from .v3_focus_public import FOCUS_COUNT, RANDOM_SEEDS, graph_focus, random_focus
from .v3_focus import validate_reference, random_summary

VERSION='steerdec-focus-control-cache-v1'
POLICY='unchanged-v1-graph-crossing-then-links-and-sha-seeded-random-100'


def scientific_identity(contract,parent,public,info,reference_sha256,reference_table_hash):
    root=Path(__file__).parent
    # D's transitive evaluator/guard/selector record is unchanged. Bind the focused
    # enumerator/verifier too; output schema, provider and packaging are excluded.
    sources=implementation_record(contract) | {
        name:fingerprint((root/name).read_text(encoding='utf-8'))
        for name in ('v3_focus.py','v3_shadow.py')}
    return {'schema':VERSION,'context':info['context'],'contract':contract.to_dict(),
        'parent':info['parent'],'parent_state_id':parent.state_id,
        'edits_used':info['edits_used'],'remaining_edits':contract.edit_budget-info['edits_used'],
        'seen_state_ids':sorted(set(info['seen_state_ids'])|{parent.state_id}),
        'scientific_source':sources,'reference_sha256':reference_sha256,
        'reference_table_hash':reference_table_hash,'focus_size':FOCUS_COUNT,
        'grammar':'G1: move/exchange/group_move_2/group_move_3; complete focused support',
        'policy':POLICY,'policy_source_sha256':fingerprint(inspect.getsource(graph_focus)+inspect.getsource(random_focus)),
        # The registered v1 random algorithm seeds from this complete input-only
        # identity. Keep it unchanged across output-interface revisions.
        'random_public_id':public.identity,'random_seeds':list(RANDOM_SEEDS)}


def compact_outcome(outcome):
    return {k:v for k,v in outcome.items() if k not in ('endpoint_derivations','seconds','runtime_claim')}


def seal_cache(identity,graph,draws,provenance):
    if len(draws)!=100: raise ValueError('Exactly 100 original controls required')
    body={'schema':VERSION,'identity':identity,'identity_hash':fingerprint(identity),
          'graph':compact_outcome(graph),
          'draws':[{'seed':seed,'outcome':compact_outcome(o)} for seed,o in zip(RANDOM_SEEDS,draws)],
          'random':random_summary(draws),'provenance':provenance}
    return body | {'cache_hash':fingerprint(body)}


def verify_cache(cache,expected):
    if cache.get('schema')!=VERSION: raise ValueError('Missing or unsupported control cache; run the explicit offline audit/import')
    if cache.get('identity')!=expected or cache.get('identity_hash')!=fingerprint(expected):
        raise ValueError('Stale scientific control cache; no hosted rebuild permitted')
    if cache.get('cache_hash')!=fingerprint({k:v for k,v in cache.items() if k!='cache_hash'}):
        raise ValueError('Control cache checksum mismatch')
    if [r['seed'] for r in cache['draws']]!=list(RANDOM_SEEDS): raise ValueError('Control seed population changed')
    outcomes=[cache['graph']]+[r['outcome'] for r in cache['draws']]
    for o in outcomes:
        if (o['reference_parity'] is not True or o['fully_assessed'] is not True
                or o['architecture_commits']!=0 or o['abstain'] is not False
                or len(o['focus'])!=FOCUS_COUNT or len(set(o['focus']))!=FOCUS_COUNT):
            raise ValueError('Incomplete control outcome')
    if cache['random']!=random_summary([r['outcome'] for r in cache['draws']]):
        raise ValueError('Control aggregate mismatch')
    return cache


def load_controls(root,entry,contract,parent,public,info,reference):
    name=entry.get('control_cache')
    manifest=_decode((Path(root)/'MANIFEST.json').read_bytes())
    if not name or name not in manifest['files']:
        raise ValueError('Control cache missing; explicit offline audit/import required, no hosted fallback')
    expected=scientific_identity(contract,parent,public,info,
        file_hash(Path(root)/entry['reference']),reference['candidate_table_hash'])
    return verify_cache(_decode((Path(root)/name).read_bytes()),expected)


def import_audit_controls(bundle_root,audit_root,audit_archive,output):
    """Explicit OFFLINE import of all 404 hash-verified pools; no candidate evaluation."""
    bundle_root,audit_root,output=map(Path,(bundle_root,audit_root,output))
    schedule=verify_bundle(bundle_root)
    manifest=_decode((audit_root/'OUTPUT_MANIFEST.json').read_bytes())
    for name,facts in manifest['files'].items():
        path=(audit_root/name).resolve()
        if not path.is_relative_to(audit_root.resolve()) or not path.is_file(): raise ValueError('Unsafe/missing audit member')
        if path.stat().st_size!=facts['bytes'] or file_hash(path)!=facts['sha256']: raise ValueError('Audit changed: '+name)
    output.mkdir(parents=True,exist_ok=False)
    audit={'path':str(Path(audit_archive).resolve()),'sha256':file_hash(audit_archive),
           'manifest_sha256':file_hash(audit_root/'OUTPUT_MANIFEST.json')}
    results=[]
    for entry in schedule['contexts']:
        contract,parent,public,info=load_context(bundle_root,entry)
        reference=load_reference(bundle_root,entry)
        validate_reference(contract,parent,reference,edits_used=info['edits_used'],seen_state_ids=info['seen_state_ids'])
        folder=audit_root/entry['name'].replace('/','-')
        focuses=_decode((folder/'frozen-control-focuses.json').read_bytes())
        proposals=[graph_focus(public)]+[random_focus(public,s) for s in RANDOM_SEEDS]
        assert focuses['graph']==proposals[0].to_dict()
        outcomes=[]; receipts=[]
        for i,proposal in enumerate(proposals):
            name='graph' if i==0 else 'random-%03d'%(i-1)
            p=folder/(name+'.json'); scan_path=folder/(name+'.scan.json.gz')
            o=_decode(p.read_bytes())
            with gzip.open(scan_path,'rb') as f: scan=_decode(f.read())
            if scan['candidate_table_hash']!=fingerprint({k:v for k,v in scan.items() if k!='candidate_table_hash'}):
                raise ValueError('Audit scan checksum mismatch')
            assert o['focus']==list(proposal.focus_components) and o['candidate_table_hash']==scan['candidate_table_hash']
            expected_gain=reference['selected']['gain'] if reference['selected'] else 0
            assert o['reference_gain']==expected_gain and o['reference_parity'] and scan['complete']
            assert o['gain']==(scan['selected']['gain'] if scan['selected'] else 0)
            outcomes.append(o)
            receipts.append({'outcome':p.relative_to(audit_root).as_posix(),'sha256':file_hash(p),
                'scan':scan_path.relative_to(audit_root).as_posix(),'scan_sha256':file_hash(scan_path),
                'candidate_table_hash':o['candidate_table_hash']})
        identity=scientific_identity(contract,parent,public,info,file_hash(bundle_root/entry['reference']),reference['candidate_table_hash'])
        cache=seal_cache(identity,outcomes[0],outcomes[1:],{'full_audit':audit,'pool_receipts':receipts,
            'method':'all 404 archived outcomes/scans hash checked; original policies matched; no rescan'})
        verify_cache(cache,identity)
        target=output/(entry['name'].replace('/','-')+'.json')
        target.write_text(canonical_json(cache)+'\n',encoding='utf-8')
        results.append({'context':entry['name'],'cache_sha256':file_hash(target),'cache_hash':cache['cache_hash'],
            'pools':len(outcomes),'operations':sum(o['generated_operations'] for o in outcomes)})
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle-root',required=True); p.add_argument('--audit-root',required=True)
    p.add_argument('--audit-archive',required=True); p.add_argument('--output',required=True)
    a=p.parse_args(); print(canonical_json(import_audit_controls(a.bundle_root,a.audit_root,a.audit_archive,a.output)))


if __name__=='__main__': main()
