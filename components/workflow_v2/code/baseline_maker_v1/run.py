"""Generic fresh source inference. No benchmark labels or historical inputs."""
import os
for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[name]='1'
import argparse,time,sys,subprocess,traceback
import numpy as np,scipy,sklearn
from global_k58.run import prepare_run,prepare_plan,persisted
from global_k54.provider import provider
from global_k54.protocol import bounds
from global_k57.features import combine
from global_k58.profile import make_profile
from global_k58.protocol import k_payload,capacity,dispatch,k_result,terms_result
from .common import *
from .build import build

from prepared_input import admit, check_features, check_maker_request, pair
from .completion import authenticate, subject, dispatch_counts


def verify_frozen(config):
    root = Path(__file__).resolve().parents[2]
    marker = root/'metadata/RELEASE_IDENTITIES.json'
    from release_view import method_config
    config_bytes = method_config(root, config)
    release = read(marker)
    for name, expected in release['files'].items():
        member = (root/name).resolve()
        require(member.is_relative_to(root) and sha(member.read_bytes()) == expected, 'FROZEN_RELEASE_DRIFT:' + name)
    cfg = json.loads(config_bytes, object_pairs_hook=unique)
    require(cfg['version'] == VERSION, 'FROZEN_METHOD_VERSION')
    return cfg, release


def execute_one(items,resources,guard,accounting,directory,config,ledger):
 if (directory/'FINAL_SEAL.json').exists():
  require(digest(read(directory/'BASELINE.json'))==read(directory/'FINAL_SEAL.json')['baseline_sha256'],'SEALED_BASELINE_DRIFT');return
 source,profile,pool,vocabulary,capsules,calibration=items;start=time.perf_counter();start_utc=now();source_hash=digest(source)
 plan=read(directory/'PAGE_PLAN.json');blocks={b['TYPE']:b for b in capsules['blocks']};terms={h:dict(terms=[],status='NO_SOURCE_TERMS',reason='NO_ALLOWED_SOURCE_TERMS',discarded_elements=[],duplicates_removed=[],truncated_valid_set=False) for h in plan['NO_SOURCE_TERMS']};results=[]
 for i,page in enumerate(plan['pages']):
  call_dir=directory/'concern'/f'page_{i+1:03d}';ret=dispatch(page['request'],page['capacity'],call_dir,resources,guard,source_hash,ledger=ledger);validation=terms_result(ret['response'],[blocks[h] for h in page['targets']]);terms.update(validation['by_TYPE'])
  result=dict(page=i+1,targets=page['targets'],request_sha256=page['request_sha256'],response_sha256=digest(ret['response']),validation=validation);exact(call_dir/'VALIDATION.json',result);results.append(result)
  print('BASELINE_MAKER_CONCERN_COMPLETE',directory.name,i+1,len(page['targets']),flush=True)
 require(set(terms)==set(vocabulary['TYPE_order']),'EVERY_TYPE_EXACTLY_ONCE');exact(directory/'TERM_DECISIONS.json',terms);exact(directory/'CONCERN_RESULTS.json',results)
 concern_seconds=time.perf_counter()-start
 if (directory/'PREPARED_A.json').exists():
  prepared=read(directory/'PREPARED_A.json');a=np.load(directory/'PREPARED_A.npy',allow_pickle=False);features=prepared['features'];feature_seconds=prepared['seconds'];require(sha(a.tobytes())==features['A']['sha256'],'RECOVERED_A_BINDING')
 else:
  tick=time.perf_counter();cpu=time.process_time();a,x,features=combine(source,vocabulary,{h:t['terms'] for h,t in terms.items()},calibration);feature_seconds=time.perf_counter()-tick
  np.save(directory/'PREPARED_A.npy',a,allow_pickle=False)
  prepared=dict(created_UTC=now(),features=features,canonical_source_order_sha256=digest(source['type_ids']),term_decisions_sha256=digest(terms),source_features_sha256=source_hash,seconds=feature_seconds,cpu_seconds=time.process_time()-cpu,K_independent=True,combine_calls=1)
  save(directory/'PREPARED_A.json',prepared)
 if (directory/'K_PROFILE.json').exists():
  kp=read(directory/'K_PROFILE.json');profile_receipt=read(directory/'K_PROFILE_RECEIPT.json');require(digest(kp)==profile_receipt['profile_sha256'] and profile_receipt['A_sha256']==sha(a.tobytes()),'PERSISTED_PROFILE_BINDING')
 else:
  kp,profile_receipt=make_profile(source,pool,capsules,terms,a,features);save(directory/'K_PROFILE.json',kp);save(directory/'K_PROFILE_RECEIPT.json',profile_receipt)
 req=k_payload(kp);cap=capacity(req,accounting,'K');require(cap['fits'],'CAPACITY_BLOCKED_NO_DISPATCH');exact(directory/'K_CAPACITY.json',cap)
 returned=dispatch(req,cap,directory/'K',resources,guard,source_hash,ledger=ledger)
 k=k_result(returned['response'],bounds(source['N']));k.update(source_features_sha256=source_hash,request_sha256=digest(req),raw_response_sha256=digest(returned['response']),prepared_A_sha256=digest(prepared),K_profile_sha256=digest(kp));k=persisted(directory/'K_DECISION.json',k)
 print('BASELINE_MAKER_K',directory.name,k['chosen_K'],k['origin'],'input_tokens',cap['input_tokens'],flush=True)
 baseline,seal=build(source,vocabulary,calibration,terms,k,directory,digest(config),a,features,feature_seconds)
 save(directory/'RUN_TIMING.json',dict(concerns_to_seal_seconds=time.perf_counter()-start,concern_dispatch_and_validation_seconds=concern_seconds,started_UTC=start_utc,sealed_UTC=seal['sealed_UTC'],source_preparation_separate=True))
 print('BASELINE_MAKER_BASELINE_SEALED',directory.name,baseline['chosen_K'],baseline['canonical_partition_hash'],flush=True)

def execute(a, runs, *, submission=None):
    tick = time.perf_counter()
    started = now()
    cfg, release = verify_frozen(a.config)
    marker = Path(__file__).resolve().parents[2]/'metadata/RELEASE_IDENTITIES.json'
    producer = sha(marker.read_bytes())
    out = Path(a.out).resolve()
    if submission is None:
        submission = (dict(form='prepared', prepared_input=runs[0]['prepared_input'])
                      if len(runs) == 1 and 'prepared_input' in runs[0] else dict(form='ordinary'))
    keys = [row['run_id'] for row in runs]
    require(keys and len(keys) == len(set(keys)) and
            all(Path(k).name == k and k not in ('', '.', '..') for k in keys), 'DISTINCT_RUN_IDS_REQUIRED')
    require(not out.exists(), 'FRESH_OUTPUT_NAMESPACE_REQUIRED')
    out.mkdir(parents=True)
    prepared, terminals, caps, bundles = {}, {}, {}, {}
    failures = []

    def block(key, stage, status, exc):
        terminals[key] = dict(run_id=key, status=status, stage=stage, cause=str(exc),
                              traceback=traceback.format_exc(), completed_UTC=now(), quality_retry=False)
        save(out/key/'TERMINAL_STATUS.json', terminals[key])

    for row in runs:
        key = row['run_id']
        try:
            bundle = admit(row['descriptor'])
            check_maker_request(bundle, submission, out)
            if 'prepared_input' in row:
                require('prepared_input' in submission and
                        digest(row['prepared_input']) == digest(submission['prepared_input']),
                        'EXPECTED_BASELINE_INPUT')
            if 'descriptor_sha256' in row:
                require(bundle['descriptor_sha256'] == row['descriptor_sha256'], 'DESCRIPTOR_HASH')
            # Maker owns this prior. It never gates imported partitions or CPU construction.
            bounds(len(bundle['type_order']))
            items = prepare_run(bundle['descriptor'], out/key, a.source_root)
            check_features(bundle, items[0], read(out/key/'SOURCE_RECEIPT.json'))
            bundles[key] = bundle
            prepared[key] = items
        except Exception as exc:
            if str(exc) == 'INPUT_DOMAIN_CONFLICT':
                block(key, 'K_domain', 'MAKER_DOMAIN_CONFLICT', exc)
            else:
                block(key, 'source', 'BLOCKED_SOURCE', exc)

    freeze = dict(version=VERSION, created_UTC=now(), config_sha256=digest(cfg),
                  request=submission,
                  release_sha256=digest(release), producer_sha256=producer,
                  code_hashes={n[5:]: h for n,h in release['files'].items() if n.startswith('code/')},
                  parent_restoration_sha256=release['files']['metadata/RESTORATION_RECEIPT.json'],
                  python=sys.version, numerical_versions=[np.__version__, scipy.__version__, sklearn.__version__],
                  source_inputs={key: dict(source=pair(bundles[key]), source_features_sha256=digest(x[0]), projection_sha256=digest(x[1]),
                      identifier_pool_sha256=digest(x[2]), vocabulary_sha256=digest(x[3]),
                      capsules_sha256=digest(x[4]), calibration_sha256=digest(x[5])) for key,x in prepared.items()},
                  runs=[dict(run_id=r['run_id'], pass_name=r['pass']) for r in runs],
                  historical_inputs=False, official_metrics_before_seal=False)
    resources = None
    try:
        # A source-only failure needs neither a GPU probe nor a provider.
        if prepared:
            from workflow_calibration import load
            calibration = getattr(a, 'calibration', None) or load(a.provider_data)
            freeze['calibration'] = calibration.binding
            freeze['gpu'] = subprocess.check_output(
                ['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],
                text=True).strip()
            require('NVIDIA L4' in freeze['gpu'], 'L4_REQUIRED')
            require(freeze['numerical_versions'] == ['2.1.3','1.16.3','1.6.1'], 'PINNED_NUMERICAL_VERSIONS')
        from workflow_operations import CallLedger
        ledger = CallLedger(out, freeze, create=True)
        save(out/'METHOD_FREEZE.json', freeze)
        if prepared:
            t = time.perf_counter()
            resources, guard, accounting, identity = provider(a.cache, out/'provider', calibration=calibration)
            model = dict(identity=identity, tokenizer=accounting.identity, calibration=accounting.workflow_binding,
                         runtime=resources.runtime,
                         load_seconds=time.perf_counter()-t)
            save(out/'MODEL_IDENTITY.json', model)
            for key, items in prepared.items():
                try:
                    caps[key] = prepare_plan(items, accounting, out/key)
                except Exception as exc:
                    block(key, 'preflight', 'BLOCKED_PREFLIGHT', exc)
            save(out/'PREFLIGHT_CAPACITY.json', caps)
            save(out/'DISPATCH_FREEZE.json', dict(created_UTC=now(), method_freeze_sha256=digest(freeze),
                model_identity_sha256=digest(model), page_plan_hashes={k:digest(read(out/k/'PAGE_PLAN.json')) for k in caps},
                runs=freeze['runs'], all_dispatch_namespaces_initially_empty=not any(out.rglob('INTENT.json'))
                and not any(out.rglob('RESPONSE.json')), historical_results_opened=False))
            for row in runs:
                key = row['run_id']
                if key in terminals:
                    continue
                try:
                    admit(row['descriptor'], expected=pair(bundles[key]))
                    execute_one(prepared[key], resources, guard, accounting, out/key, cfg, ledger)
                    checked = subject(row['descriptor'], out/key, key)
                    terminals[key] = dict(run_id=key, status='SEALED', seal_sha256=digest(checked['seal']),
                                          evidence=checked['evidence'], completed_UTC=now())
                    save(out/key/'TERMINAL_STATUS.json', terminals[key])
                except Exception as exc:
                    block(key, 'inference', 'BLOCKED_DURING_INFERENCE', exc)
    except Exception as exc:
        failures.append(dict(stage='setup_or_dispatch', cause=str(exc), traceback=traceback.format_exc()))
        for key in keys:
            if key not in terminals:
                block(key, 'setup', 'BLOCKED_SETUP', exc)
    finally:
        if resources is not None:
            try:
                resources.close()
            except Exception as exc:
                failures.append(dict(stage='cleanup', cause=str(exc), traceback=traceback.format_exc()))

    seals = {}
    for key in keys:
        marker = out/key/'FINAL_SEAL.json'
        if marker.exists():
            try:
                seals[key] = read(marker)
            except Exception as exc:
                failures.append(dict(run_id=key, stage='seal_readback', cause=str(exc)))
    barrier = dict(status='COMPLETE', started_UTC=started, completed_UTC=now(), producer_sha256=producer,
                   seals=seals, terminals=terminals, run_count=len(keys), final_baselines=len(seals),
                   failures=failures, official_evaluations=0, historical_results_read=False,
                   total_scientific_seconds=time.perf_counter()-tick, extra_repeats=0, best_of_selection=False)
    barrier.update(dispatch_counts(out, keys))
    for row in runs:
        key = row['run_id']
        if terminals[key]['status'] != 'SEALED':
            continue
        try:
            authenticate(row['descriptor'], out/key, key, barrier=barrier, single=False)
        except Exception as exc:
            failures.append(dict(run_id=key, stage='reconciliation', cause=str(exc), traceback=traceback.format_exc()))
    if failures or any(terminals[k]['status'] != 'SEALED' for k in keys):
        barrier['status'] = 'SEALED_OR_BLOCKED'
    save(out/'ALL_OUTPUTS_SEALED.json', barrier)
    require(barrier['status'] == 'COMPLETE', 'MAKER_BLOCKED: ' + str(out/'ALL_OUTPUTS_SEALED.json'))
    completions = {row['run_id']: authenticate(row['descriptor'], out/row['run_id'], row['run_id'],
                                                 single=False)['completion'] for row in runs}
    print('MAKER_ALL_OUTPUTS_SEALED', len(seals), len(runs), flush=True)
    return dict(status='BASELINE_SEALED_SUCCESS', producer_sha256=producer, barrier=str(out/'ALL_OUTPUTS_SEALED.json'),
                request=freeze['request'], completions=completions,
                new_model_calls=barrier['actual_K_calls'] + barrier['actual_concern_calls'])


def arguments(parser=None):
 p=parser or argparse.ArgumentParser();p.add_argument('--source-root',type=Path)
 for n in ('config','out','provider-data','cache'):p.add_argument('--'+n,type=Path,required=True)
 return p
def main():
    parser = arguments()
    parser.add_argument('--descriptor', type=Path, required=True)
    parser.add_argument('--accepted-input', type=Path)
    parser.add_argument('--accepted-sha256')
    args = parser.parse_args()
    row = dict(run_id='current_monolith', descriptor=str(args.descriptor), **{'pass':'primary'})
    request = None
    if args.accepted_input is not None:
        data = args.accepted_input.read_bytes()
        require(sha(data) == args.accepted_sha256, 'EXPECTED_BASELINE_INPUT')
        row['prepared_input'] = json.loads(data, object_pairs_hook=unique)
        request = dict(form='prepared', prepared_input=row['prepared_input'])
    elif args.accepted_sha256 is not None:
        parser.error('--accepted-sha256 requires --accepted-input')
    result = execute(args, [row], submission=request)
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__=='__main__':main()
