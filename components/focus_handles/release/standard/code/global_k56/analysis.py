"""Post-seal saved-output diagnostics only; never used to accept an owner."""
from collections import Counter
import math,statistics
from global_k54.comparison import changes as inherited_changes,full_row,compare_vectors

def changes(a,b):
 result=inherited_changes(a,b)
 cell=result['fields']['SM']
 if 0<cell['A']<1e-9:
  cell['relative_change_percent']=None;cell['relative_percentage_note']='N/A: positive SM reference below the predeclared meaningful denominator threshold 1e-9'
 return result

def distribution(values):
 return dict(count=len(values),minimum=min(values) if values else None,median=statistics.median(values) if values else None,maximum=max(values) if values else None,total=sum(values))

def periodic_suffix(sequence):
 n=len(sequence);minimum=max(12,math.ceil(n/2));best=None
 for length in range(n,minimum-1,-1):
  tail=sequence[n-length:]
  if any(x is None for x in tail):continue
  for period in range(1,5):
   if all(tail[i]==tail[i-period] for i in range(period,len(tail))):
    return dict(flagged=True,period=period,length=length,start_slot_0=n-length,page_slots=n,pattern=tail[:period])
 return dict(flagged=False,page_slots=n)

def page_statistics(sequence):
 valid=[x for x in sequence if x is not None];counts=Counter(valid)
 return dict(periodic_suffix=periodic_suffix(sequence),raw_sequence=sequence,service_counts=dict(sorted(counts.items())),maximum_service_share=max(counts.values())/len(valid) if valid else None,valid_slots=len(valid),target_slots=len(sequence),report_only=True)

def sample_handles(table):
 targets=[r for r in table if r['raw_model_service_id'] is not None or r['origin']=='HOST_COMPLETED']
 counts=Counter(r['raw_model_service_id'] for r in targets if r['raw_model_service_id'] is not None)
 largest=min(counts,key=lambda s:(-counts[s],s)) if counts else None
 selected=[r['TYPE'] for r in targets[:4]]+[r['TYPE'] for r in targets if r['raw_model_service_id']==largest][:4]+[r['TYPE'] for r in targets[-4:]]
 chosen=set(selected)
 return [r for r in table if r['TYPE'] in chosen],dict(rule='First four canonical targets, first four targets of the largest raw model-owned service (tie service ID), and last four canonical targets; deduplicate; no metric or basis-quality selection',largest_raw_service_id=largest,selected_TYPEs=[r['TYPE'] for r in table if r['TYPE'] in chosen])
