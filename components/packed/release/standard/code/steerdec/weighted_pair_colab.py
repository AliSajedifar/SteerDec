"""Explicit later hosted workflow. No live work on import or without the start flag."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import traceback
from time import perf_counter

from .colab_runtime import ensure_pinned_binary, OwnedOllama, PINNED_OLLAMA_VERSION, gpu_facts
from .pilot_readiness import observed_request, run_readiness
from .v3_focus_colab import validate_gpu
from .v3_focus_provider import client_for_focus
from .weighted_pair_bundle import load_bundle, sha
from .weighted_episode_protocol import VERSION, DECLARATION
from .weighted_episode import run_episode
from .weighted_pilot import write_new
from .weighted_pair_report import build_report, tables
from .weighted_pair_export import archive_audit, export_review
from .weighted_representation import require


def save_checked(source, destination):
    source,destination=Path(source),Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    expected=sha(source.read_bytes())
    if not destination.exists():shutil.copyfile(source,destination)
    require(sha(destination.read_bytes())==expected,'immutable_drive_copy_mismatch')


def setup_native(root):
    """Reuse the pinned owned runtime and native readiness; no warmup generation."""
    validate_gpu(gpu_facts());runtime=ensure_pinned_binary(root.parent/'runtime-workspace')
    write_new(root/'runtime.json',runtime)
    owned=OwnedOllama(root.parent/'runtime-workspace',root,runtime['binary'])
    try:
        write_new(root/'server-start.json',owned.start(allow=True))
        client=client_for_focus(allow_live=True,http_timeout=900)
        with (root/'setup-provider-events.jsonl').open('x',encoding='utf-8') as stream:
            def record(event,**fields):
                stream.write(json.dumps({'event':event,**fields},sort_keys=True,allow_nan=False)+'\n');stream.flush();os.fsync(stream.fileno())
            version,error=observed_request(client,record,request_id='weighted-setup:version',endpoint='version')
            require(not error and version.get('version')==PINNED_OLLAMA_VERSION,'pinned_ollama_version')
            tags,error=observed_request(client,record,request_id='weighted-setup:tags',endpoint='tags')
            require(not error and isinstance(tags.get('models'),list),'installed_inventory_missing')
            matches=[m for m in tags['models'] if m.get('name')==DECLARATION['model'] or m.get('model')==DECLARATION['model']]
            require(len(matches)<=1,'ambiguous_installed_model')
            if not matches:
                write_new(root/'model-pull-start.json',{'model':DECLARATION['model'],'generation_starts':0})
                subprocess.run([runtime['binary'],'pull',DECLARATION['model']],env=owned._env(),check=True,timeout=1800)
            ready=run_readiness(client,output_dir=root/'readiness',allow_load=True)
            require(ready['ready'],'native_readiness_failed:'+str(ready.get('reason')))
            observed=ready['final'];loaded=[m for m in observed['observations']['ps']['models'] if m.get('name')==DECLARATION['model'] or m.get('model')==DECLARATION['model']]
            require(len(loaded)==1 and type(loaded[0].get('size_vram')) is int and loaded[0]['size_vram']>0,'GPU_residency_unverified')
            write_new(root/'native-preflight.json',{'model':DECLARATION['model'],'digest':observed['model_digest'],
                'allocated_context':observed['allocated_context'],'server_version':version['version'],
                'logical_attempt_ceiling':9,'generation_start_ceiling':9,'separately_logged_empty_preload':True})
        return owned,client,observed['model_digest']
    except BaseException:
        owned.stop(allow=True)
        raise


def hosted_run(input_zip, output, work_folder, *, allow_live=False, bootstrap_evidence=None):
    require(allow_live is True,'weighted_paired_default_off')
    root=Path(output);root.mkdir(parents=True,exist_ok=False);evidence=root/'audit';evidence.mkdir()
    folder=Path(work_folder);require(folder.is_dir(),'explicit_Drive_work_folder_missing')
    bundle=state=owned=None;ledger=None;failure=None;start=perf_counter();report=None
    source=Path(__file__).resolve().parents[1]
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()
    try:
        if bootstrap_evidence is not None:
            bootstrap=Path(bootstrap_evidence)
            require(bootstrap.is_dir(),'bootstrap_evidence_directory')
            shutil.copytree(bootstrap,evidence/'bootstrap')
        require(not subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=source,text=True),'tracked_source_changed')
        bundle=load_bundle(input_zip,head) # source/profile/P0/weights/envelope BEFORE any GPU/provider.
        write_new(evidence/'source-input-binding.json',bundle['binding'])
        write_new(evidence/'protocol-settings.json',DECLARATION)
        write_new(evidence/'weighted-prompt-readiness.json',bundle['readiness'])
        write_new(evidence/'control-parity.json',bundle['control_parity'])
        # Repacking the same exact semantic input cannot allocate nine fresh slots.
        ledger=folder/'weighted-paired-episodes'/bundle['binding']['metadata_sha256']
        ledger.mkdir(parents=True,exist_ok=True)
        if (ledger/'episode.jsonl').exists():
            state=run_episode(bundle['model_inputs'],ledger,None,None,bundle['binding'],enabled=True)
        else:
            owned,client,digest=setup_native(evidence)
            state=run_episode(bundle['model_inputs'],ledger,client,digest,bundle['binding'],enabled=True)
    except BaseException as exc:
        failure={'type':type(exc).__name__,'message':str(exc)}
        write_new(evidence/'hosted-failure.json',failure)
        (evidence/'failure-traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
        if ledger is not None and (ledger/'episode.jsonl').exists():
            try:state=run_episode(bundle['model_inputs'],ledger,None,None,bundle['binding'],enabled=True)
            except Exception as recover:
                write_new(evidence/'reconstruction-failure.json',{'type':type(recover).__name__,'message':str(recover)})
    finally:
        if owned is not None:
            try:owned.stop(allow=True)
            except BaseException as exc:write_new(evidence/'server-stop-failure.json',{'type':type(exc).__name__,'message':str(exc)})
        if ledger is not None:
            snapshot=evidence/'episode-ledger';snapshot.mkdir()
            for p in ledger.iterdir():
                if p.is_file() and not p.name.endswith('.lock'):shutil.copyfile(p,snapshot/p.name)
        write_new(evidence/'hosted-timing.json',{'wall_seconds':perf_counter()-start,
            'scope':'input verification, optional setup, model episode/reconstruction and server stop; excludes reporting/export',
            'graph_control_recomputations':0,'full_G1_scans':0})
    if bundle is not None and state is not None:
        try:
            completed=subprocess.run([os.sys.executable,str(source/'scripts/report_weighted_pair.py'),
                '--input-zip',str(input_zip),'--published-sha',head,'--ledger',str(ledger),'--output',str(evidence/'results')],
                cwd=source,capture_output=True,text=True,timeout=300)
            (evidence/'report.stdout.txt').write_text(completed.stdout,encoding='utf-8')
            (evidence/'report.stderr.txt').write_text(completed.stderr,encoding='utf-8')
            require(completed.returncode==0,'closed_diagnostic_report_failed')
            report=json.loads((evidence/'results/REPORT.json').read_text(encoding='utf-8'))
        except BaseException as exc:
            failure={'type':type(exc).__name__,'message':str(exc)}
            write_new(evidence/'report-failure.json',failure)
    if report is None:
        report=build_report(bundle,state,failure=failure) if bundle is not None else {
            'protocol':VERSION,'declaration':DECLARATION,'status':'INPUT_OR_SETUP_FAILED','scientific_status':'NOT_STARTED',
            'binding':{'published_sha':head},'failure':failure,'generation_starts':0,'projects':{},'rounds':[], 'endpoints':[]}
        write_new(evidence/'REPORT_INCOMPLETE.json',report)
    if failure:report['failure']=failure
    input_reference={'filename':Path(input_zip).name,'path':str(Path(input_zip).resolve()),'sha256':sha(Path(input_zip).read_bytes()),'bytes':Path(input_zip).stat().st_size}
    immutable=folder/'weighted-paired-inputs'/(input_reference['sha256']+'.zip')
    try:save_checked(input_zip,immutable);input_reference['path']=str(immutable)
    except Exception as exc:write_new(evidence/'input-persistence-failure.json',{'type':type(exc).__name__,'message':str(exc)})
    write_new(evidence/'INPUT_REFERENCE.json',input_reference)
    destination=folder/'weighted-paired-results'/(root.parent.name+'-'+root.name)
    try:destination.mkdir(parents=True,exist_ok=False)
    except OSError as exc:
        write_new(evidence/'output-persistence-failure.json',{'type':type(exc).__name__,'message':str(exc),'local_audit_retained':True})
        destination=None
    audit=archive_audit(evidence,root/'FULL_AUDIT.zip')
    try:save_checked(root/'FULL_AUDIT.zip',destination/'FULL_AUDIT.zip');audit['path']=str(destination/'FULL_AUDIT.zip')
    except Exception:pass # Local full audit remains referenced when Drive copying fails.
    review=export_review(root/'AI_REVIEW.zip',report=report,audit=audit,input_reference=input_reference,state=state,
        implementation={'published_sha':head,'verdict':'Actual closed development run; all failures retained. No general efficacy conclusion.'},
        failure_files={p.name:p.read_bytes() for p in evidence.iterdir() if p.is_file() and 'failure' in p.name})
    try:save_checked(root/'AI_REVIEW.zip',destination/'AI_REVIEW.zip');review['drive_path']=str(destination/'AI_REVIEW.zip')
    except Exception:pass
    result={'status':report['status'],'scientific_status':report['scientific_status'],'review':review,
            'full_audit':{k:v for k,v in audit.items() if k!='members'},'generation_starts':report['generation_starts'],
            'failure':failure,'live_prompt_token_fit':'only actual provider observations can establish fit'}
    write_new(root/'DELIVERY.json',result)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--input-zip',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--work-folder',required=True);parser.add_argument('--bootstrap-evidence');parser.add_argument('--allow-live-episode',action='store_true');args=parser.parse_args()
    print(json.dumps(hosted_run(args.input_zip,args.output,args.work_folder,allow_live=args.allow_live_episode,bootstrap_evidence=args.bootstrap_evidence)))


if __name__=='__main__':main()
