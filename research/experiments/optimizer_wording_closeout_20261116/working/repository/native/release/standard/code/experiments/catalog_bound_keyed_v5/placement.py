"""Invocation-bound 14B placement facts, verified after actual owner load."""
import re
from .contract import require,sha,identity
from .profile import PROFILE
def receipt(log_bytes,invocation,loaded,runtime,*,current_process,log_end):
    require(invocation['process']==current_process and runtime['invocation']==invocation,'PLACEMENT_CURRENT_PROCESS')
    require(log_end==invocation['log_start']+len(log_bytes),'PLACEMENT_LOG_OFFSET')
    require(runtime['runtime_archive_sha256']==PROFILE['runtime_archive_sha256'] and runtime['manifest_sha256']==PROFILE['model_digest'] and runtime['model_vocabulary_metadata_equal'] is True,'PLACEMENT_PINNED_RUNTIME_MODEL')
    require(runtime['binary_sha256']==PROFILE['runtime_binding']['artifact_sha256'],'PLACEMENT_RUNTIME_BINARY')
    require(loaded['name']==PROFILE['model'] and loaded['digest']==PROFILE['model_digest'] and loaded['context_length']==32768,'PLACEMENT_EXACT_MODEL_CONTEXT')
    require(loaded['size_vram']>=loaded['size']>0,'EXACT_14B_FULL_GPU_LOAD_REQUIRED')
    text=log_bytes.decode('utf-8',errors='replace')
    # The pinned loader reports repeating + output layers. The input embedding
    # buffer facts remain explicit; no unrelated multimodal/projector contract.
    layers=[tuple(map(int,x)) for x in re.findall(r'offloaded\s+(\d+)/(\d+)\s+layers to GPU',text)]
    require(bool(layers) and layers[-1]==(49,49),'EXACT_14B_49_LAYERS_REQUIRED')
    result=dict(status='PASS',profile_identity=identity(PROFILE),invocation=invocation,model=loaded,
        runtime_binary_sha256=runtime['binary_sha256'],log_sha256=sha(log_bytes),log_start=invocation['log_start'],log_end=log_end,
        offloaded_layers=layers[-1],model_buffers_mib=re.findall(r'(\w+) model buffer size\s*=\s*([\d.]+) MiB',text),
        admitted_gpu_uuid=invocation['gpu_uuid'],options=PROFILE['options'],max_loaded_models=1,
        scope='Exact model/context and provider full-GPU size accounting plus 49/49 repeating/output layers; raw model-buffer placements retained.')
    result['identity']=identity(result)
    return result
