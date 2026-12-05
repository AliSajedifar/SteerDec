"""Independent report-binding and arithmetic checks; no construction or official scoring."""
from pathlib import Path
import argparse,math,zipfile,struct
from .common import *
from global_k54.affinity import validate,canonical
from global_k56.analysis import changes,compare_vectors

def verify(root):
 root=Path(root);local_read=__import__('global_k57.common',fromlist=['read']).read;parent_refs=local_read(root/'PARENT_REFERENCES.json');parent=Path(parent_refs['parent']['drive_path']);require(sha(parent.read_bytes())==parent_refs['parent']['sha256'],'PARENT_IDENTITY');archive=zipfile.ZipFile(parent)
 def resolve(path):
  path=Path(path)
  if path.exists():return local_read(path)
  ref=parent_refs['references'][path.relative_to(root).as_posix()];b=archive.read(ref['member']);require(len(b)==ref['bytes'] and sha(b)==ref['sha256'],'PARENT_REFERENCE_BYTES');return json.loads(b)
 read=resolve
 execution=read(root/'SOURCE_AND_EXECUTION.json');sealed=execution['all_output_seals'];meta=read(root/'BASELINE_METADATA.json');comparisons=read(root/'METRIC_COMPARISONS.json');terms=read(root/'TERM_TABLE.json');ks=read(root/'K_DECISIONS.json');calls=read(root/'MODEL_CALLS.json');trace=read(root/'CONSTRUCTION_RECEIPTS.json');verification=read(root/'VERIFICATION.json');vectors={}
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
 repeat=read(root/'REPEAT_ANALYSIS.json');computed=compare_vectors(vectors['daytrader__primary'],vectors['daytrader__fresh_repeat']);require(all(repeat['membership'][n]==v for n,v in computed.items()),'REPEAT_MEMBERSHIP_ARITHMETIC')
 cost=read(root/'COSTS.json');require(sum(len(v) for v in calls.values())==cost['totals']['all_model']['calls'],'ACTUAL_CALL_COUNT')
 profiles=read(root/'K_PROFILES.json');prepared=read(root/'PREPARED_A_RECEIPTS.json')
 from .protocol import k_payload
 from global_k54.protocol import template
 for key,pp in profiles.items():
  profile,receipt=pp['profile'],pp['receipt'];require(digest(profile)==receipt['profile_sha256']==ks[key]['K_profile_sha256'],'PROFILE_BINDING')
  require(digest(prepared[key])==ks[key]['prepared_A_sha256']==trace[key]['prepared_A_sha256'],'PRE_K_A_BINDING')
  require(prepared[key]['features']==trace[key]['features'] and receipt['A_sha256']==trace[key]['features']['A']['sha256'],'SAME_A_INPUT')
  kcall=next(c for c in calls[key] if c['kind']=='K');req=read(root/kcall['request_file']);require(req==k_payload(profile),'EXACT_NEW_K_REQUEST')
  require(prepared[key]['created_UTC']<=receipt['created_UTC']<=kcall['intent']['started_UTC'],'PRE_K_ORDER')
  for call in calls[key]:
   if call['kind']=='concern':require(call['response']['completed_UTC']<=prepared[key]['created_UTC'],'CONCERNS_FIRST')
  require(len(profile['TYPE_rows'])==meta[key]['N'] and [r[0] for r in profile['TYPE_rows']]==list(range(meta[key]['N'])),'COMPLETE_K_PROFILE')
  spectrum=profile['header']['spectrum'];prefix=spectrum['raw_eigenvalue_prefix'];require(sha(struct.pack('<'+'d'*len(prefix),*prefix))==receipt['spectrum']['raw_prefix_sha256'],'RAW_FLOAT64_SPECTRUM_HASH')
  for row in spectrum['gap_rows']:
   j=row['j'];require(row['lambda_j']==(prefix[j-1] if j<=len(prefix) else None) and row['lambda_next']==(prefix[j] if j<len(prefix) else None),'EIGENVALUE_INDEX')
   require(row['gap']==(prefix[j]-prefix[j-1] if j<len(prefix) else None),'RAW_GAP_ARITHMETIC')
 archive.close()
 notebook=root/'Task58_verified_record.ipynb'
 if notebook.exists():
  nb=read(notebook);require(nb['nbformat']==4 and nb['metadata']['task']=='Task58','NOTEBOOK_METADATA')
  for cell in nb['cells']:
   if cell['cell_type']=='code':compile(''.join(cell['source']),'Task58_verified_record','exec')
 return dict(status='PASS',checks=['five_seals','one_membership_export_per_run','exact_TYPE_K','grounded_terms','request_response_hashes','signed_metric_arithmetic','denominators','repeat_ARITHMETIC','actual_call_count','notebook_if_present','parent_byte_references','exact_new_K_profile','pre_K_A_identity','concerns_first','raw_spectral_gap_arithmetic'],new_model_calls=0,new_constructions=0,new_official_evaluations=0)
def main():
 p=argparse.ArgumentParser();p.add_argument('--results',type=Path,required=True);a=p.parse_args();result=verify(a.results);save(a.results/'INDEPENDENT_VERIFICATION.json',result);print('TASK58_VERIFIED',json.dumps(result))
if __name__=='__main__':main()
