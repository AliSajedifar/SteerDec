"""Synthetic invariants only; no benchmark model calls or candidate scoring."""
import os
for n in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):os.environ[n]='1'
import json,math
import numpy as np
from .protocol import terms_result,k_payload
from .features import calibrate,combine
from .identifiers import tokens,prepare_capsules
from .common import *
from global_k56.protocol import payload as old_payload
from global_k54.construct import cut_at_k
from global_k54.affinity import repair,validate

def main():
 blocks=[dict(TYPE='T0001',allowed_terms=['alpha','beta','delta','epsilon','gamma','zeta']),dict(TYPE='T0002',allowed_terms=['trade'])]
 response=lambda t:dict(response=t,done=True,done_reason='stop',eval_count=1)
 x=terms_result(response('{"T0002":["trade"],"T0001":["alpha","alpha","bad",3]}'),blocks)
 assert x['by_TYPE']['T0001']['terms']==['alpha'] and x['by_TYPE']['T0001']['status']=='PARTIAL_FILTERED' and x['by_TYPE']['T0002']['terms']==['trade']
 x=terms_result(response('{"T0001":["alpha"],"T0001":["beta"],"T0002":[]}'),blocks);assert x['by_TYPE']['T0001']['status']=='INVALID_OR_MISSING' and x['by_TYPE']['T0002']['status']=='VALID_EMPTY'
 x=terms_result(response('{"T0001":["zeta","alpha","beta","delta","epsilon","gamma"],"extra":[]}'),blocks);assert x['by_TYPE']['T0001']['status']=='TRUNCATED_VALID_SET' and x['by_TYPE']['T0001']['terms']==['alpha','beta','delta','epsilon','gamma'] and x['extra_TYPE_keys']==['extra']
 bad=response('{"T0001":["alpha"]}');bad['done_reason']='length';assert all(r['status']=='INVALID_OR_MISSING' for r in terms_result(bad,blocks)['by_TYPE'].values())
 assert tokens('getXMLTradeAccount2ID',{'get'})==['account','id','trade','xml']
 hs=[f'T{i+1:04d}' for i in range(8)];types=['type'+str(i) for i in range(8)];source=dict(N=8,type_ids=types,graph=dict(positive_pairs=[[types[i],types[(i+1)%8],i+1] for i in range(8)]))
 own={h:['alpha','beta'] if i<4 else ['beta','gamma'] for i,h in enumerate(hs)};v=dict(N=8,TYPE_order=hs,vocabulary=['alpha','beta','gamma'],idf=dict(alpha=1.7,beta=1.,gamma=1.7),source_terms=own)
 _,_,c=calibrate(source,v);selected={h:[own[h][0]] for h in hs};a,x,meta=combine(source,v,selected,c);changed=dict(selected);changed[hs[-1]]=['gamma'];a2,x2,m2=combine(source,v,changed,c)
 assert np.array_equal(a[:-1,:-1],a2[:-1,:-1]) and c['alpha']==.75 and c['beta']==.25
 empty={h:[] for h in hs};_,_,me=combine(source,v,empty,c);assert me['realized_semantic_mass']==0 and me['nominal_beta']==.25 and me['realized_structural_mass']>.749999
 before,trace=cut_at_k(a,3);after,repair_trace=repair(before,a);assert len(validate(after,8))==3
 zero=dict(N=8,type_ids=types,graph=dict(positive_pairs=[]));vz=dict(v,source_terms={h:[] for h in hs});_,_,cz=calibrate(zero,vz);az,_,mz=combine(zero,vz,empty,cz);assert not az.any() and cz['status']=='NO_PAIRWISE_SOURCE_SIGNAL'
 print(json.dumps(dict(status='PASS',checks=['explicit_key_lookup','partial_filter','duplicate_key_zero','empty_distinct','lexical_truncation','truncated_whole_zero','tokenizer','fixed_source_scales','unchanged_pair_invariance','empty_selection_keeps_weights','exact_occupied_K','zero_source_signal'],benchmark_runs=0,model_calls=0)))
if __name__=='__main__':main()
