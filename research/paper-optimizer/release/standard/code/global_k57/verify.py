"""Independent report-binding and arithmetic checks; no construction or official scoring."""
from pathlib import Path
import argparse,math
from .common import *
from global_k54.affinity import validate,canonical
from global_k56.analysis import changes,compare_vectors

def verify(root):
 root=Path(root);execution=read(root/'SOURCE_AND_EXECUTION.json');sealed=execution['all_output_seals'];meta=read(root/'BASELINE_METADATA.json');comparisons=read(root/'METRIC_COMPARISONS.json');terms=read(root/'TERM_TABLE.json');ks=read(root/'K_DECISIONS.json');calls=read(root/'MODEL_CALLS.json');trace=read(root/'CONSTRUCTION_RECEIPTS.json');verification=read(root/'VERIFICATION.json');vectors={}
 require(sealed['run_count']==len(meta)==5 and verification['all_sealed_UTC']<=verification['historical_access_UTC']<=verification['evaluation_started_UTC'],'SEAL_BARRIER')
 for key,b in meta.items():
  export=read(root/'exports'/(key+'.json'));z=[int(r['service_id'][1:])-1 for r in export['assignment']];vectors[key]=z;type_order=[r['entity_id'] for r in export['assignment']];require(len(set(type_order))==len(z)==b['N'] and canonical(z)==z and len(validate(z,len(z)))==ks[key]['chosen_K']==b['chosen_K']==export['occupied_K'],'EXACT_TYPE_K')
  require(digest(z)==b['canonical_partition_hash'] and digest(export)==sealed['seals'][key]['export_sha256'] and digest(dict(b,canonical_assignment=z,type_order=type_order))==sealed['seals'][key]['baseline_sha256'],'MEMBERSHIP_SEAL')
  require(digest(trace[key])==sealed['seals'][key]['construction_sha256'],'CONSTRUCTION_SEAL');objects={}
  for n,ref in execution['input_object_references'][key].items():
   value=read(root/ref['file']);require(digest(value)==ref['sha256'],'SOURCE_OBJECT_HASH');objects[n]=value
  table={r['TYPE']:{n:x for n,x in r.items() if n not in ('TYPE','exact_name')} for r in terms[key]};require(digest(table)==sealed['seals'][key]['term_decisions_sha256'],'TERM_DECISION_SEAL')
  blocks={r['TYPE']:r for r in objects['CAPSULES']['blocks']};require(set(table)==set(blocks),'TYPE_TERM_COVERAGE')
  for h,r in table.items():require(r['terms']==sorted(set(r['terms'])) and len(r['terms'])<=5 and set(r['terms'])<=set(blocks[h]['allowed_terms']),'GROUNDED_TERMS')
  actual=comparisons[key]['actual'];require(abs(actual['Static_ICP']-actual['B']/actual['T'])<1e-12 and abs(actual['IFN']-actual['R']/actual['K'])<1e-12,'METRIC_DENOMINATORS')
  for n,c in comparisons[key].items():
   if n.startswith('vs_'):require(changes(c['reference_A'],actual)==c,'SIGNED_COMPARISON_ARITHMETIC')
  for row in calls[key]:
   req=read(root/row['request_file']);require(digest(req)==row['intent']['request_sha256']==row['response']['request_sha256'],'REQUEST_HASH');require(row['response']['completed_UTC']<=sealed['seals'][key]['sealed_UTC'],'CALL_BEFORE_SEAL')
 repeat=read(root/'REPEAT_ANALYSIS.json');computed=compare_vectors(vectors['daytrader__primary'],vectors['daytrader__fresh_repeat']);require(all(repeat['membership'][n]==v for n,v in computed.items()),'REPEAT_MEMBERSHIP_ARITHMETIC');require(repeat['scale_property']['status']=='PASS','FIXED_SCALE_PROPERTY')
 cost=read(root/'COSTS.json');require(sum(len(v) for v in calls.values())==cost['totals']['all_model']['calls'],'ACTUAL_CALL_COUNT')
 notebook=root/'Task57_verified_record.ipynb'
 if notebook.exists():
  nb=read(notebook);require(nb['nbformat']==4 and nb['metadata']['task']=='Task57','NOTEBOOK_METADATA')
  for cell in nb['cells']:
   if cell['cell_type']=='code':compile(''.join(cell['source']),'Task57_verified_record','exec')
 return dict(status='PASS',checks=['five_seals','one_membership_export_per_run','exact_TYPE_K','grounded_terms','request_response_hashes','signed_metric_arithmetic','denominators','repeat_ARITHMETIC','actual_call_count','notebook_if_present'],new_model_calls=0,new_constructions=0,new_official_evaluations=0)
def main():
 p=argparse.ArgumentParser();p.add_argument('--results',type=Path,required=True);a=p.parse_args();result=verify(a.results);save(a.results/'INDEPENDENT_VERIFICATION.json',result);print('TASK57_VERIFIED',json.dumps(result))
if __name__=='__main__':main()
