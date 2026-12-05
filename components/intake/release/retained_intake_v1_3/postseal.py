"""One unchanged official evaluation and one nonoptimizing native bind, after seal."""
import argparse,sys,time,traceback
from pathlib import Path
from intake import read,write,identity,require,command,now

def main():
 p=argparse.ArgumentParser();p.add_argument('--assets',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--descriptor',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
 require(not a.out.exists(),'CREATE_ONCE_POSTSEAL_OUTPUT');a.out.mkdir(parents=True)
 sys.path.insert(0,str(a.assets/'p5/code'))
 from baseline_maker_v1.run import verify_frozen
 from baseline_maker_v1.common import digest
 verify_frozen(a.assets/'p5/metadata/METHOD_CONFIG.json')
 b=read(a.baseline/'BASELINE.json');seal=read(a.baseline/'FINAL_SEAL.json');export=read(a.baseline/'BASELINE_EXPORT.json');handoff=read(a.baseline/'CONSUMER_HANDOFF.json');source=read(a.baseline/'SOURCE_FEATURES.json')
 require(digest(b)==seal['baseline_sha256'] and digest(export)==seal['export_sha256'] and digest(handoff)==seal['handoff_sha256'] and digest(source)==seal['source_features_sha256'],'SEALED_OUTPUT_DRIFT')
 write(a.out/'EVALUATION_INTENT.json',dict(started_UTC=now(),seal_identity=identity(a.baseline/'FINAL_SEAL.json'),official_evaluation_limit=1,native_bind_limit=1,optimizer_calls=0))
 from global_k54.official import measure
 metrics=measure(source,b['canonical_assignment']);write(a.out/'OFFICIAL_METRICS.json',metrics)
 write(a.out/'configuration.json',handoff['configuration']);write(a.out/'assignment.json',handoff['assignment'])
 native=dict(status='NOT_RUN',optimizer_calls=0)
 try:
  command([sys.executable,'-B',a.descriptor.parent/'consumer.py','bind','--input-dir',a.descriptor.parent,'--runtime-root',a.assets/'p5/code/consumer_runtime','--configuration',a.out/'configuration.json','--assignment',a.out/'assignment.json','--output',a.out/'NATIVE_BIND.json'],a.out/'NATIVE_BIND_COMMAND.json')
  bound=read(a.out/'NATIVE_BIND.json');require(all(v==0 for v in bound['used_budgets'].values()),'NONZERO_NATIVE_SEARCH_BUDGET')
  native=dict(status='PASS',initial_Q=bound['snapshot']['start']['parent_Q'],used_budgets=bound['used_budgets'],identity=identity(a.out/'NATIVE_BIND.json'),optimizer_calls=0)
 except Exception as e:native=dict(status='BLOCKED',cause=str(e),traceback=traceback.format_exc(),optimizer_calls=0)
 write(a.out/'RUN_RESULT.json',dict(status='SEALED_BASELINE',K=b['chosen_K'],K_origin=b['K_origin'],N=b['N'],sizes=b['sizes'],canonical_partition_hash=b['canonical_partition_hash'],membership=export['assignment'],services=export['services'],seal=seal,seal_file=identity(a.baseline/'FINAL_SEAL.json'),official_metrics=metrics,official_evaluations=1,native_bind=native,completed_UTC=now()))
 print('POSTSEAL_COMPLETE',b['chosen_K'],metrics,native,flush=True)
if __name__=='__main__':main()
