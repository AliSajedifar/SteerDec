"""Cheap pre-root single visible CUDA-device check; no VRAM admission policy."""
import os,platform,sys
from .contract import require
def admit_gpu(diagnostics):
    with diagnostics.step('GPU_ADMISSION',policy='Exactly one usable visible CUDA device; memory is recorded, never a fixed floor.') as row:
        require(sys.platform=='linux','PINNED_RUNTIME_REQUIRES_LINUX_X86_64')
        require(platform.machine()=='x86_64','PINNED_RUNTIME_ARCHITECTURE')
        result=diagnostics.subprocess('VISIBLE_GPU_QUERY',['nvidia-smi','--query-gpu=name,memory.total,driver_version,uuid','--format=csv,noheader,nounits'],timeout=30)
        rows=[x.split(',') for x in result.stdout.strip().splitlines() if x.strip()]
        require(all(len(x)==4 and x[1].strip().isdigit() and int(x[1])>0 and x[2].strip() and x[3].strip().startswith('GPU-') for x in rows),'GPU_QUERY_FORMAT')
        visible=os.environ.get('CUDA_VISIBLE_DEVICES')
        if visible is not None:
            tokens=visible.split(',')
            require(len(tokens)==1 and tokens[0].strip() not in ('','-1'),'EXACTLY_ONE_VISIBLE_CUDA_GPU_REQUIRED')
            token=tokens[0].strip()
            if token.isdigit():rows=[rows[int(token)]] if int(token)<len(rows) else []
            else:rows=[x for x in rows if x[3].strip()==token]
        require(len(rows)==1,'EXACTLY_ONE_VISIBLE_CUDA_GPU_REQUIRED')
        selected=rows[0]
        row['selected_gpu']=dict(name=selected[0].strip(),total_mib=int(selected[1]),driver=selected[2].strip(),uuid=selected[3].strip())
        return dict(gpu=result.stdout,rows=rows,selected=selected)
