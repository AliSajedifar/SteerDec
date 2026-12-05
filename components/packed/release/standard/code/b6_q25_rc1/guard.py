"""Fail-closed Task24 allowlist at setup, download, load, request and replay."""
import hashlib
from .binding import HERE,BASE,read,raw,sha,require

LOCK_SHA='da53282b883cde0ce22428d050df6ba930bc95ebd4b83120c0e300db343e4a6e'
class ModelBlocked(ValueError):pass
def check(ok,where):
    if not ok:raise ModelBlocked('BLOCKED_MODEL_IDENTITY:'+where)
def lock():
    b=(HERE/'MODEL_LOCK.json').read_bytes()
    check(sha(b)==LOCK_SHA,'LOCK_FILE_CHANGED')
    return read(HERE/'MODEL_LOCK.json')
def identity(values,where):
    expected=lock()
    keys=('target_model','model_weight_sha256','model_weight_bytes','model_manifest_digest','model_template_sha256','quantization')
    check(all(values.get(k)==expected[k] for k in keys),where)
    return {k:expected[k] for k in keys}
def profile(profile):
    expected=lock()
    check(profile['model']==expected['target_model'] and
          profile['model_blob_digest']=='sha256:'+expected['model_weight_sha256'] and
          profile['model_digest']==expected['model_manifest_digest'] and
          profile['quantization']==expected['quantization'] and
          profile['template']['provider_template_sha256']==expected['model_template_sha256'],'SETUP_PROFILE')
    return expected
def request(payload,kind,model=None):
    expected=lock()
    check(payload.get('model')==expected['target_model'] and (model is None or model==expected['target_model']),'REQUEST_TAG')
    bounded=kind in ('bounded_initial','bounded_recovery')
    cap=8192 if kind=='initial' or bounded else 256
    check(payload.get('options') in [dict(num_ctx=32768,num_predict=cap,temperature=.2,seed=s) for s in (1730,2718)],'REQUEST_OPTIONS')
    check(payload.get('stream') is payload.get('truncate') is payload.get('shift') is False and payload.get('keep_alive')=='30m','REQUEST_TRANSPORT')
    check(set(payload)=={'model','system','prompt','stream','truncate','shift','keep_alive','options'}|({'format'} if kind!='initial' else set()),'REQUEST_FIELDS')
    if bounded:check(type(payload['format']) is dict and payload['format'].get('type')=='object','BOUNDED_NATIVE_SHAPE')
    return expected
def historical():
    q=read(HERE/'Q25_RUNTIME_IDENTITY.json')
    return identity(dict(target_model=q['model'],model_weight_sha256=q['weight_sha256'],model_weight_bytes=q['weight_bytes'],
        model_manifest_digest=q['manifest_digest'],model_template_sha256=q['template_sha256'],quantization=q['placement']['details']['quantization_level']),'HISTORICAL')

class Guard:
    def __init__(self,resources):
        from r2_pair.runtime_support.profile import PROFILE
        self.resources=resources;self.lock=profile(PROFILE);historical();self.weight_stat=None
    def disk(self,full=False):
        from r2_pair.runtime_support.runtime import manifest_locator
        r=self.resources;models=r.prepared['models'];m,_,_=manifest_locator(models)
        check(sha(m.read_bytes())==self.lock['model_manifest_digest'],'DISK_MANIFEST')
        blob=models/'blobs'/('sha256-'+self.lock['model_weight_sha256'])
        st=blob.stat();check(st.st_size==self.lock['model_weight_bytes'],'WEIGHT_BYTES')
        current=(st.st_size,st.st_mtime_ns,st.st_ino)
        if full or self.weight_stat!=current:
            with blob.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
            check(actual==self.lock['model_weight_sha256'],'WEIGHT_HASH')
            self.weight_stat=current
        return dict(weight_sha256=self.lock['model_weight_sha256'],weight_bytes=st.st_size,stat=list(current),
            verification='FULL_SHA256' if full else 'IMMUTABLE_OWNED_FILE_STAT_WITH_REHASH_ON_CHANGE')
    def live(self,full=False):
        disk=self.disk(full)
        r=self.resources;r.verify_loaded()
        q=r.client.post('/api/show',dict(model=self.lock['target_model'],verbose=True))
        values=dict(target_model=r.loaded['name'],model_weight_sha256=disk['weight_sha256'],model_weight_bytes=disk['weight_bytes'],
            model_manifest_digest=r.loaded['digest'],model_template_sha256=sha(q['template'].encode()),quantization=q['details']['quantization_level'])
        identity(values,'LOADED_BEFORE_OR_AFTER')
        return dict(identity=values,disk=disk,placement=r.placement['identity'],parameters=q.get('parameters'),
                    runtime_binary_sha256=r.runtime['binary_sha256'],native=r.gate.identity)
