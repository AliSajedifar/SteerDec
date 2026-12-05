from va.main_seed import repetition_seed
"""Owner entry point. Preparation never executes this live main."""
import argparse,json,shutil
from pathlib import Path
from .common import ROOT,raw,sha,read
from .loader import campaign
from .runner import run_pair

def provider(local,output):
    from .runtime_support.runtime import Resources
    from steerdec.medium_capacity import Accounting
    from steerdec.pilot_model_replay_provider import ReplayOllamaClient
    from steerdec.pilot_runtime import PilotRuntime
    from steerdec.vgr_native_reuse import qualified_gate
    resources=Resources(local,output)
    closed=False;setup_receipt=None
    def close():
        nonlocal closed,setup_receipt
        if not closed:
            closed=True
            try:resources.close()
            finally:setup_receipt=resources.diagnostics.publish_setup()
    try:
        # B6 owner routing requires one L4; retain the original admission and
        # provisioning implementation, passing its receipt through once.
        with resources.diagnostics.step('PROVIDER_PREPARATION'):
            from .runtime_support.admission import admit_gpu
            from .common import require
            admitted=admit_gpu(resources.diagnostics)
            require(admitted['selected'][0].strip()=='NVIDIA L4','B6_REQUIRES_ONE_NVIDIA_L4')
            resources.prepare_cuda(admission=admitted)
            resources.load_and_verify()
            reference=read(ROOT/'tokenizer/TOKENIZER_REFERENCE.json')
            accounting=Accounting(resources.gate.vocab,reference,{c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
            converter=ROOT/'native/schema-converter-linux';converter.chmod(0o755)
            native=qualified_gate(converter,resources.gate.vocab,output/'native',read(ROOT/'pair_data/NATIVE_CAPABILITY.json'))
            client=ReplayOllamaClient(PilotRuntime(max_retries=0).to_dict(),'qwen2.5:14b',base_url=resources.client.base,allow_live=True,transport_timeout_seconds=900)
            from .runtime_support.availability import PlacedClient
            (output/'infrastructure.json').write_bytes(raw(dict(runtime=resources.runtime,placement=resources.placement,accounting=accounting.identity,
                setup_invocation_id=resources.diagnostics.summary.identity['invocation_id'],
                empty_prompt_load_requests=1,live_test_generations=0,project_generation_options=dict(seed=repetition_seed(),temperature=.2,num_ctx=32768,num_predict=2048))))
            return PlacedClient(resources,client),accounting,native,close
    except BaseException as exc:
        from .runtime_support.diagnostics import exception_chain
        diagnostic=resources.diagnostics.snapshot(exc)
        diagnostic['model_process_started']=resources.process is not None
        try:close()
        except BaseException as secondary:
            diagnostic['secondary_errors']=(diagnostic['secondary_errors']+[dict(phase='CLEANUP',error=exception_chain(secondary))])[-8:]
        diagnostic['setup_summary']=setup_receipt
        diagnostic['secondary_errors']=(diagnostic['secondary_errors']+resources.diagnostics.publication_errors)[-8:]
        exc.r2_provisioning_diagnostics=diagnostic
        raise

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',type=Path,required=True);ap.add_argument('--root',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--runtime',type=Path,required=True);ap.add_argument('--resume',action='store_true');ap.add_argument('--export-only',action='store_true');a=ap.parse_args()
    a.output.mkdir(parents=True,exist_ok=True);m=campaign()
    m=dict(m,input_archive_sha256=sha(a.input.read_bytes()))
    if a.export_only:
        from .subject import export_only
        result=export_only(m,a.root,ROOT)
    else:
        result=run_pair(m,a.root,resume=a.resume,provider_factory=lambda:provider(a.runtime,a.output),source=ROOT)
    target=a.output/'tm_b_result.zip';shutil.copyfile(result['review']['path'],target);result['review']['path']=str(target)
    (a.output/'OWNER_RESULT.json').write_bytes(raw(result));print(json.dumps(result))
if __name__=='__main__':main()
