"""Existing exact model provisioner, without legacy campaign/consumer imports."""
from .common import read,require
def provider(local,output):
 from r2_pair.runtime_support import runtime
 from r2_pair.runtime_support.profile import PROFILE
 from r2_pair.runtime_support.admission import admit_gpu
 from steerdec.medium_capacity import Accounting
 from b6_q25_rc1 import guard as guard24
 from b6_q25_rc1.binding import BASE
 guard24.profile(PROFILE);guard24.historical();original=runtime.install_exact_model
 def install(models,diagnostics):
  guard24.profile(PROFILE);path=runtime.acquire_exact_manifest(models,diagnostics);m=read(path);lock=guard24.lock()
  weight=[x for x in m['layers'] if x.get('mediaType')=='application/vnd.ollama.image.model']
  guard24.check(len(weight)==1 and weight[0]['digest']=='sha256:'+lock['model_weight_sha256'] and weight[0]['size']==lock['model_weight_bytes'],'DOWNLOAD_MANIFEST_WEIGHT')
  return original(models,diagnostics)
 runtime.install_exact_model=install;resources=None
 try:
  resources=runtime.Resources(local,output);guard=guard24.Guard(resources);admission=admit_gpu(resources.diagnostics)
  require(admission['selected'][0].strip()=='NVIDIA L4','PINNED_L4_REQUIRED');guard24.profile(PROFILE);resources.prepare_cuda(admission=admission)
  resources.ensure();guard.disk(full=True);guard24.profile(PROFILE);resources.load_and_verify();actual=guard.live(full=True)
  reference=read(BASE/'tokenizer/TOKENIZER_REFERENCE.json')
  accounting=Accounting(resources.gate.vocab,reference,{c['request_file']:(BASE/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
  return resources,guard,accounting,actual
 except BaseException:
  if resources is not None:resources.close()
  raise
 finally:runtime.install_exact_model=original
