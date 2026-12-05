"""Cached four-context read-only diagnostic; only new valid model foci are evaluated."""
import argparse
import csv
import gzip
import hashlib
import os
from pathlib import Path
from time import perf_counter
import traceback

from .v3_turbomq import canonical_json
from .v3_focus_public import render, INTERFACE_VERSION
from .v3_focus_bundle import unpack_bundle, verify_bundle, load_context, load_reference, file_hash
from .v3_focus_cache import load_controls
from .v3_focus import validate_reference, evaluate_focus, reference_index
from .v3_focus_artifacts import archive_audit, package_results
from .pilot_integrity import assess_request

STOP_POLICY='stop-on-first-malformed-v1; remaining contexts not dispatched; no replacement'
LIMITATIONS=('Exploratory outcome-exposed DEVELOPMENT contexts; zero architecture commits. '
 'Full scientific E0 not completed; LLM efficacy not established. '
 'At most four new logical calls; no retries/repairs. Stop further dispatch on the first malformed response. '
 'Cached graph and all 100 fixed random draws per context are offline controls, not model observations. '
 'Source omissions and FlowChat original-source identity limitations remain recorded. '
 'Compact results require the hash-referenced immutable input/control bundle.')


def write_json(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:
        f.write(canonical_json(value)+'\n'); f.flush(); os.fsync(f.fileno())


def archive_output(root):
    target=Path(root).with_suffix('.zip'); archive_audit(root,target); return target


def display_value(value):
    if value is None: return 'N/A'
    exact=str(value); decimal=f'{float(value):.6f}'
    return decimal+' ('+exact+')' if len(exact)<=48 else decimal+' (exact in summary.json)'


def table_text(results):
    lines=['|Context|Model outcome / reason|Model gain / capture|Graph gain / capture|Random mean gain / capture (100)|Attempts|',
           '|---|---|---|---|---|---:|']
    for item in results:
        model=item.get('model_evaluation'); graph=item['graph']; random=item['random']
        label=item['model_status'] if model is None else model['status']
        reason=item.get('model_reason','').replace('|','/').replace('\n',' ')
        def values(o,gain='gain',capture='captured_gain'):
            return 'N/A' if o is None else display_value(o[gain])+' / '+display_value(o[capture])
        lines.append(f"|{item['context']}|{label}{': '+reason if reason else ''}|{values(model)}|{values(graph)}|"
                     f"{values(random,'mean_gain','mean_captured_gain')}|{item.get('physical_generation_requests',0)}|")
    return '\n'.join(lines)+'\n'


def prepare_cached_contexts(root,schedule):
    """Controller-only integrity preflight before ANY dispatch; never passed to a policy."""
    contexts=[]
    for entry in schedule['contexts']:
        start=perf_counter(); contract,parent,public,info=load_context(root,entry)
        reference=load_reference(root,entry)
        validation=validate_reference(contract,parent,reference,edits_used=info['edits_used'],seen_state_ids=info['seen_state_ids'])
        reference_seconds=perf_counter()-start
        start=perf_counter(); cache=load_controls(root,entry,contract,parent,public,info,reference)
        contexts.append({'entry':entry,'contract':contract,'parent':parent,'public':public,'info':info,
            'reference':reference,'cache':cache,'validation':validation,
            'reference_seconds':reference_seconds,'cache_seconds':perf_counter()-start})
    return contexts


def run_diagnostic(bundle,output,*,model_policy=None,prepared=None,package=True):
    root=Path(output); root.mkdir(parents=True,exist_ok=False)
    summary={'interface_version':INTERFACE_VERSION,'stop_policy':STOP_POLICY,'status':'INCOMPLETE',
        'live_model_calls':0,'logical_calls':0,'physical_generation_starts':0,'results':[],
        'decision_authority':False,'architecture_commits':0,'limitations':LIMITATIONS,
        'preflight_supplied':prepared is not None,
        'control_evaluations':0,'control_focus_rebuilds':0,
        'timing_seconds':{'reference_validation':0,'cache_verification':0,'model_wrappers':0,
            'generation_transport':0,'new_model_focus_evaluation':0}}
    start=perf_counter(); bundle_root=root/'inputs'
    try:
        if prepared is None:
            schedule=unpack_bundle(bundle,bundle_root)
            contexts=prepare_cached_contexts(bundle_root,schedule)
        else: bundle_root,schedule,contexts=prepared
        write_json(root/'input-receipt.json',{'sha256':file_hash(bundle),'schedule':schedule})
        for ctx in contexts:
            entry,public=ctx['entry'],ctx['public']; folder=root/entry['name'].replace('/','-'); folder.mkdir()
            ctx['folder']=folder
            rendered=render(public); rendered.verify(rendered.payload['model'])
            write_json(folder/'model-payload.json',rendered.payload)
            write_json(folder/'prompt-preview.json',{'interface_version':INTERFACE_VERSION,'public_context_sha256':public.identity,
                'payload_sha256':hashlib.sha256(rendered.payload_json.encode()).hexdigest(),
                'system_and_prompt_bytes':len((rendered.payload['system']+rendered.payload['prompt']).encode()),
                'token_envelope':assess_request(rendered.payload).to_dict(),
                'barrier':'Only immutable public parent projection enters render/policy; no cache/reference data'})
            summary['timing_seconds']['reference_validation']+=ctx['reference_seconds']
            summary['timing_seconds']['cache_verification']+=ctx['cache_seconds']
        # Only PublicContext crosses the policy boundary. Freeze every scheduled
        # response before evaluating any new focus or comparing its quality.
        outputs={}; stopped=None
        for ctx in contexts:
            name=ctx['entry']['name']
            if model_policy is None: continue
            if stopped is not None:
                outputs[name]={'status':'NOT_DISPATCHED_SCHEMA_STOP','focus':None,
                    'reason':'Stopped after malformed response in '+stopped,'physical_generation_requests':0}
            else:
                summary['logical_calls']+=1
                response=model_policy.choose_focus(ctx['public']); outputs[name]=response
                if response['status']=='malformed': stopped=name
                summary['timing_seconds']['model_wrappers']+=response.get('model_seconds',0)
                summary['timing_seconds']['generation_transport']+=response.get('completion_details',{}).get('elapsed_generation_transport_seconds',0)
            response=outputs[name]; proposal=response['focus']
            write_json(ctx['folder']/'model-response.json',{**response,'focus':None if proposal is None else proposal.to_dict()})
        for ctx in contexts:
            entry,cache,folder=ctx['entry'],ctx['cache'],ctx['folder']; response=outputs.get(entry['name'])
            item={'context':entry['name'],'parent_state_id':ctx['parent'].state_id,
                'reference_gain':cache['graph']['reference_gain'],'graph':cache['graph'],
                'random':{k:v for k,v in cache['random'].items() if k!='gain_distribution'},
                'model_status':'NOT_RUN_OFFLINE' if response is None else response['status'],
                'model_reason':'' if response is None else response.get('reason',response.get('failure_kind','')),
                'physical_generation_requests':0 if response is None else response['physical_generation_requests'],
                'model_evaluation':None,'cache_hash':cache['cache_hash'],'cache_identity_hash':cache['identity_hash']}
            write_json(folder/'reference-check.json',ctx['validation'])
            write_json(folder/'control-receipt.json',{'cache_hash':cache['cache_hash'],'identity_hash':cache['identity_hash'],
                'cache_file':entry['control_cache'],'cache_file_sha256':file_hash(Path(bundle_root)/entry['control_cache']),
                'full_audit':cache['provenance']['full_audit'],'pools_reused':101,'control_evaluations':0})
            if response is not None and response['focus'] is not None:
                before=perf_counter()
                outcome,scan=evaluate_focus(ctx['contract'],ctx['parent'],response['focus'],
                    edits_used=ctx['info']['edits_used'],seen_state_ids=ctx['info']['seen_state_ids'],
                    reference=ctx['reference'],index=reference_index(ctx['reference']))
                summary['timing_seconds']['new_model_focus_evaluation']+=perf_counter()-before
                item['model_evaluation']=outcome
                with gzip.open(folder/'model-focus.scan.json.gz','xb') as f: f.write((canonical_json(scan)+'\n').encode())
                write_json(folder/'model-focus.json',outcome)
                gain=outcome['gain']; gains=cache['random']['gain_distribution']
                item['model_comparisons']={'gain_minus_graph':gain-cache['graph']['gain'],
                    'gain_minus_random_mean':gain-cache['random']['mean_gain'],
                    'random_draws_with_gain_at_most_model':sum(g<=gain for g in gains),
                    'random_draws_strictly_below_model':sum(g<gain for g in gains)}
            summary['results'].append(item); write_json(folder/'summary.json',item)
            print(table_text([item]),flush=True)
        verify_bundle(bundle_root); summary['immutable_input_check']='PASS'
        summary['status']='COMPLETE_OFFLINE_CACHE_CHECK' if model_policy is None else 'COMPLETE_DIAGNOSTIC'
        if stopped: summary['status']='STOPPED_MALFORMED_SCHEMA'
        elif model_policy is not None and any(i['model_status']=='provider_failure' for i in summary['results']):
            summary['status']='COMPLETE_WITH_PROVIDER_FAILURES'
    except BaseException as exc:
        summary['status']='FAILED_PARTIAL_EVIDENCE_PRESERVED'
        summary['error']={'type':type(exc).__name__,'message':str(exc)}
        (root/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
        raise
    finally:
        if model_policy is not None:
            summary['physical_generation_starts']=model_policy.generation_starts
            summary['live_model_calls']=model_policy.generation_starts if model_policy.client.origin=='live_ollama' else 0
        summary['elapsed_seconds']=perf_counter()-start
        write_json(root/'summary.json',summary)
        times=summary['timing_seconds']
        timing=('\nLogical slots: '+str(summary['logical_calls'])+'; physical generation starts: '+str(summary['physical_generation_starts'])+
            '; live calls: '+str(summary['live_model_calls'])+'; architecture commits: 0.\n\n'+
            'Seconds: '+', '.join(k+'='+format(v,'.3f') for k,v in times.items())+
            '. Control evaluation/rebuild: 0. Generation transport is included in model wrapper time. '
            'Reference/cache times include any supplied preflight; elapsed runner time excludes preflight supplied by the host.\n')
        (root/'table.md').write_text(table_text(summary['results'])+timing+'\n'+LIMITATIONS+'\n',encoding='utf-8')
        with (root/'table.csv').open('x',newline='',encoding='utf-8') as stream:
            columns=['context','model_status','model_reason','attempts']+[p+'_'+m+'_'+f for p in ('model','graph','random_mean') for m in ('gain','capture') for f in ('decimal','exact')]
            writer=csv.DictWriter(stream,fieldnames=columns); writer.writeheader()
            for item in summary['results']:
                row={'context':item['context'],'model_status':item['model_status'],'model_reason':item['model_reason'],'attempts':item['physical_generation_requests']}
                for label,outcome,gain,capture in [('model',item['model_evaluation'],'gain','captured_gain'),('graph',item['graph'],'gain','captured_gain'),('random_mean',item['random'],'mean_gain','mean_captured_gain')]:
                    for metric,key in [('gain',gain),('capture',capture)]:
                        value=None if outcome is None else outcome[key]
                        row[label+'_'+metric+'_decimal']='' if value is None else format(float(value),'.9f')
                        row[label+'_'+metric+'_exact']='' if value is None else str(value)
                writer.writerow(row)
        print(timing,flush=True)
        if package:
            audit=archive_audit(root,root.with_name(root.name+'-audit.zip'))
            receipt=package_results(root,root.with_suffix('.zip'),audit=audit,
                input_reference={'path':str(Path(bundle).resolve()),'sha256':file_hash(bundle) if Path(bundle).is_file() else None})
            print('COMPACT_RESULTS_ZIP',receipt,flush=True)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-zip',required=True); parser.add_argument('--output',required=True)
    args=parser.parse_args(); run_diagnostic(args.input_zip,args.output)


if __name__=='__main__': main()
