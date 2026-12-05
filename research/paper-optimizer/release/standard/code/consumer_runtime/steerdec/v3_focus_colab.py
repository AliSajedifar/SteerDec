"""Explicit later hosted execution. Importing this module has no side effects."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import traceback
from time import perf_counter

from .colab_runtime import ensure_pinned_binary,OwnedOllama,PINNED_OLLAMA_VERSION,gpu_facts
from .pilot_readiness import observed_request,run_readiness
from .v3_focus_public import MODEL,NUM_CTX
from .v3_focus_provider import client_for_focus,FocusModelPolicy
from .v3_focus_bundle import unpack_bundle,file_hash
from .v3_focus_runner import run_diagnostic,write_json,prepare_cached_contexts,LIMITATIONS
from .v3_focus_artifacts import archive_audit,package_results


def validate_gpu(facts):
    if facts.get('status')!='observed': raise ValueError('A Colab GPU runtime is required')
    memory=[]
    for row in facts.get('rows',[]):
        try: memory.append(float(row.rsplit(',',1)[1].strip()))
        except (ValueError,IndexError): pass
    if not memory or max(memory)<22000:
        raise ValueError('This declared 14B/32768-context setup requires >=22000 MiB on one GPU; choose L4/A100 or a suitable runtime. No model or context reduction is permitted.')
    return facts


def hosted_run(input_zip,output,*,allow_live=False,http_timeout=900,defer_packaging=False):
    if allow_live is not True: raise ValueError('Explicit later --allow-live-focus execution required')
    client=client_for_focus(allow_live=True,http_timeout=http_timeout)
    root=Path(output); root.mkdir(parents=True,exist_ok=False)
    owned=None; start=perf_counter(); phase=start; times={}
    try:
        # Inputs and exact published code must be valid before installation or model pull.
        schedule=unpack_bundle(input_zip,root/'preflight-inputs')
        source=Path(__file__).resolve().parent.parent
        head=subprocess.run(['git','rev-parse','HEAD'],cwd=source,check=True,capture_output=True,text=True).stdout.strip()
        if schedule.get('published_sha')!=head:
            raise ValueError('Input bundle is not bound to this published source SHA')
        if subprocess.run(['git','status','--porcelain','--untracked-files=no'],cwd=source,
                           check=True,capture_output=True,text=True).stdout:
            raise ValueError('Tracked source changed before hosted execution')
        write_json(root/'source-input-binding.json',{'published_sha':head,'input_zip_sha256':file_hash(input_zip)})
        # Missing/stale scientific caches fail before GPU setup or model dispatch.
        prepared=(root/'preflight-inputs',schedule,prepare_cached_contexts(root/'preflight-inputs',schedule))
        times['input_reference_cache_preflight']=perf_counter()-phase; phase=perf_counter()
        validate_gpu(gpu_facts())
        runtime=ensure_pinned_binary(root/'runtime-workspace')
        write_json(root/'runtime.json',runtime)
        owned=OwnedOllama(root/'runtime-workspace',root,runtime['binary'])
        write_json(root/'server-start.json',owned.start(allow=True))
        with (root/'provider-events.jsonl').open('x',encoding='utf-8') as stream:
            def record(event,**fields):
                stream.write(json.dumps({'event_type':event,**fields},sort_keys=True,allow_nan=False)+'\n')
                stream.flush(); os.fsync(stream.fileno())
            version,error=observed_request(client,record,request_id='focus-setup:version',endpoint='version')
            if error or version.get('version')!=PINNED_OLLAMA_VERSION: raise ValueError('Pinned server version unavailable/mismatched')
            tags,error=observed_request(client,record,request_id='focus-setup:tags',endpoint='tags')
            if error or type(tags.get('models')) is not list: raise ValueError('Installed model inventory unavailable')
            matches=[m for m in tags['models'] if m.get('name')==MODEL or m.get('model')==MODEL]
            if len(matches)>1: raise ValueError('Ambiguous installed model identity')
            if not matches:
                write_json(root/'model-pull-start.json',{'model':MODEL,'operation':'later user-authorized model download','logical_focus_calls':0})
                # Reuse the owned runtime environment; its original pull() is 7B-only.
                subprocess.run([runtime['binary'],'pull',MODEL],env=owned._env(),check=True,timeout=1800)
            readiness=run_readiness(client,output_dir=root/'readiness',allow_load=True)
            if not readiness['ready']: raise ValueError('Model readiness failed: '+readiness['reason'])
            observed=readiness['final']
            loaded=[m for m in observed['observations']['ps']['models'] if m.get('name')==MODEL or m.get('model')==MODEL]
            if len(loaded)!=1 or type(loaded[0].get('size_vram')) is not int or loaded[0]['size_vram']<=0:
                raise ValueError('Model residency on GPU not observed')
            write_json(root/'focus-preflight.json',{'model':MODEL,'resolved_digest':observed['model_digest'],
                'allocated_context':observed['allocated_context'],'required_context':NUM_CTX,
                'server_version':version['version'],'loaded_model':loaded[0],
                'timeout':client.timeout_diagnostic,'max_logical_calls':4,'max_generation_transport_attempts':4,
                'preload_accounted_separately':True,'no_repair_or_retry':True})
            policy=FocusModelPolicy(client,record,observed['model_digest'])
            times['gpu_runtime_model_readiness']=perf_counter()-phase; phase=perf_counter()
            result=run_diagnostic(input_zip,root/'diagnostic',model_policy=policy,prepared=prepared,package=False)
            times['new_responses_and_focus_evaluation']=perf_counter()-phase
            write_json(root/'hosted-summary.json',{'status':result['status'],'logical_calls':result['logical_calls'],
                'live_model_calls':result['live_model_calls'],'limitations':LIMITATIONS})
    except BaseException as exc:
        write_json(root/'hosted-failure.json',{'type':type(exc).__name__,'message':str(exc),'limitations':LIMITATIONS})
        (root/'failure-traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
        raise
    finally:
        if owned is not None:
            try: owned.stop(allow=True)
            except BaseException as exc:
                write_json(root/'server-stop-failure.json',{'type':type(exc).__name__,'message':str(exc)})
        write_json(root/'hosted-timing.json',{'seconds':times,'total_before_packaging':perf_counter()-start,
            'control_recomputation':0,'setup_behavior_unchanged':True})
        # The notebook packages once after adding both captured output streams.
        if not defer_packaging:
            audit=archive_audit(root,root.with_name(root.name+'-audit.zip'))
            receipt=package_results(root,root.with_name(root.name+'-results.zip'),audit=audit,
                input_reference={'path':str(Path(input_zip).resolve()),'sha256':file_hash(input_zip)})
            print('COMPACT_RESULTS_ZIP',receipt,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-zip',required=True); parser.add_argument('--output',required=True)
    parser.add_argument('--allow-live-focus',action='store_true')
    parser.add_argument('--http-timeout',type=float,default=900)
    parser.add_argument('--defer-packaging',action='store_true',help='Notebook packages once after capturing stdout/stderr')
    args=parser.parse_args()
    hosted_run(args.input_zip,args.output,allow_live=args.allow_live_focus,http_timeout=args.http_timeout,
               defer_packaging=args.defer_packaging)


if __name__=='__main__': main()
