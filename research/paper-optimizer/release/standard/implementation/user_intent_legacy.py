"""Read-only V1.1 producer boundary, invoked only after exact source validation."""
from pathlib import Path
import sys,json

if __name__=='__main__':
    worker=Path(__file__).resolve().parent
    release=Path(sys.argv[1]).resolve()
    # Put the authenticated historical producer ahead of this successor helper.
    sys.path[:0]=[str(release/'implementation'),str(release/'code')]
    import user_intent_adapter as a
    from global_k54.common import read
    from single_adapter import authenticate
    data=json.load(sys.stdin);p=data['parent'];auth=p.pop('authentication')
    p['auth']=authenticate(auth['descriptor'],auth['baseline'],auth['run_id'])
    for k in ['path','maker_manifest','original_bind','original_receipt','derived_binding']:
        if k in p:p[k]=Path(p[k])
    if data['action']=='edit':
        path=Path(data['path']);v=read(path)
        expected=a.apply(v['plan'],p['assignment'],p['rules'],p['catalog'],p['entities'],base_snapshot_id=p['base_snapshot_id'],lineage=p['lineage'])
        a.require(expected==v['edit'],'BINDING_ERROR','Historical edit allocation/semantics')
        original=read(a.checked_reference(v['original_consumer_bind'],path));a.validate_original(original,p['auth'])
        bound=read(a.checked_reference(v['derived_binding'],path))
        a.require(bound==a.derive_binding(original,expected,v['base_snapshot_id'],p['lineage']),'BINDING_ERROR','Historical producing-source derivation')
        result=dict(Q_exact=bound['snapshot']['start']['parent_Q'],legacy_IDs_preserved=True)
    else:
        assert data['action']=='endpoint'
        sys.path.append(str(worker))
        from user_intent_state import verify_native
        result=verify_native(p,data['result_path'],data['seal_path'],data.get('archive_path'))
    print(json.dumps(result))
