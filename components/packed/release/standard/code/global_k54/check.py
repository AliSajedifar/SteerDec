"""Small synthetic checks before dispatch; no benchmark input or model calls."""
import json
import numpy as np
from .protocol import bounds,decode
from .construct import cut_at_k
from .affinity import repair,validate
def main():
 cases=[]
 for n,expected in [(4,(3,3)),(23,(3,7)),(37,(4,9)),(118,(6,16)),(100,(5,15)),(1000,(16,30))]:
  b=bounds(n);assert (b['lo'],b['hi'])==expected;cases.append('bounds_'+str(n))
 for n in (0,-1,True,2.0,1,2,3,10000):
  try:bounds(n)
  except ValueError:pass
  else:raise AssertionError('invalid domain accepted')
  cases.append('rejected_domain_'+str(n))
 b=bounds(23)
 for body,valid in [('{"k":5}',True),('{"k":true}',False),('{"k":5.0}',False),('{"k":5,"k":6}',False),('{"k":8}',False),('{"k":4,"x":1}',False),('prose',False)]:
  d=decode(dict(done=True,done_reason='stop',eval_count=5,response=body),b);assert d['valid']==valid
  if not valid:assert d['decision_source']=='HOST_SQRT_FALLBACK' and d['chosen_K']==5
  cases.append('schema_'+body)
 for n,k,expected in [(6,3,[0,0,0,1,1,2]),(7,3,[0,0,0,1,1,1,2]),(9,4,[0,0,0,0,1,1,1,2,3])]:
  a=np.zeros((n,n));z,c=cut_at_k(a,k);assert z==expected and c['merge_count']==n-k and c['materialized_complete_vectors']==1
  zz,r=repair(z,a);assert zz==z and not r['moves'] and len(validate(zz,n))==k;cases.append('zero_affinity_exact_tie_'+str(n))
 a=np.array([[0,1,0,0,0,0],[1,0,0,0,0,0],[0,0,0,1,0,0],[0,0,1,0,0,0],[0,0,0,0,0,1],[0,0,0,0,1,0]],dtype=float)
 z,c=cut_at_k(a,3);assert z==[0,0,1,1,2,2];zz,r=repair(z,a);assert zz==z;cases.append('three_known_pairs')
 print(json.dumps(dict(status='PASS',synthetic_cases=len(cases),cases=cases,benchmark_scientific_runs=0,model_calls=0)))
if __name__=='__main__':main()
