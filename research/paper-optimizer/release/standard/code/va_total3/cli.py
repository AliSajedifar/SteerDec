"""Nine fresh fixed-K cells through the maintained durable workflow."""
import sys
from pathlib import Path
from va.common import ROOT,read,raw,sha,require
from va_k12 import cli as maintained
from va_k12.profile import prepare as consume,check
from . import protocol
from .protocol import CONDITION,REVISION,NAMES,ROOT_ID,ORDER,PROBE_KS
provider=maintained.provider
initialize=protocol.run
decoded_final=protocol.decoded_final

def prepare(*args,**kwargs):return consume(*args,**kwargs,protocol=protocol)
def export(*args,**kwargs):
    from .report import export as f
    return f(*args,**kwargs)
def evaluate(*args,**kwargs):
    from .evaluate import evaluate as f
    return f(*args,**kwargs)

def validate(plan):
    require((plan['condition'],plan['version'],plan['batch_id'])==(CONDITION,REVISION,ROOT_ID),'TOTAL_PLAN_CONDITION')
    require([s['subject'] for s in plan['subjects']]==plan['subject_order']==NAMES,'TOTAL_SUBJECTS')
    require([(c['subject'],c['fixed_k']) for c in plan['cells']]==ORDER,'TOTAL_EXACT_NINE_CELLS')
    require((plan['ordinary_starts'],plan['maximum_project_starts'],plan['R2_starts'])==(9,18,0),'TOTAL_BUDGET')
    require(plan['automatic_selection'] is False and plan['automatic_followup'] is False,'TOTAL_NO_SELECTION_OR_FOLLOWUP')
    require(all(c['id']==c['subject']+f"-K{c['fixed_k']:02d}" and c['ordinary_starts']==1 and c['maximum_starts']==2 for c in plan['cells']),'TOTAL_CELL_LIMITS')
    require(plan['pins']==dict(model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,num_ctx=32768,num_predict=4096),'TOTAL_PLAN_PINS')
    require(len(plan['all_ten_retained'])==10 and 'foodfrenzy' in plan['all_ten_retained'],'TOTAL_ALL_TEN')
    for s in plan['subjects']:
        require(sha((ROOT/s['descriptor_member']).read_bytes())==s['descriptor_sha256'],'TOTAL_DESCRIPTOR')
        e=maintained.bound(s['evidence']);q=maintained.bound(s['qualification'])
        require(q['status']=='PASS' and q['condition']==CONDITION and q['version']==REVISION and q['descriptor_sha256']==s['descriptor_sha256'] and q['evidence_sha256']==sha(raw(e)),'TOTAL_NATIVE_BINDING')
        require(all(sha((ROOT/n).read_bytes())==h for n,h in q['source_files'].items()),'TOTAL_QUALIFIED_SOURCE')
        require(e['representation']['envelope_sha256']==sha(e['text'].encode()),'TOTAL_ENVELOPE')
        require(list(e['owner_aliases'])==sorted(e['owner_aliases']) and set(e['owner_aliases'].values())==set(e['components']),'TOTAL_ALIAS_COVER')
        check(e,12);require(e['consumption_profile']['descriptor_sha256']==s['descriptor_sha256'],'TOTAL_PROFILE_DESCRIPTOR')
        require([(r['K'],r['stage']) for r in q['native_rows']]==[(k,stage) for k in PROBE_KS for stage in ('ORDINARY','CORRECTION_COLLAPSED','CORRECTION_NONEMPTY_OVERLOAD')],'TOTAL_NATIVE_RECEIPTS')
        maintained.bound(s['references']) # Detached reporting only; never passed to protocol.
    return plan

def spec(subject,k,e):
    return dict(maintained.spec(subject,k,e),version=REVISION,condition=CONDITION)

def run(plan,root,output,runtime,*,resume=False):
    return maintained.run(plan,root,output,runtime,resume=resume,workflow=sys.modules[__name__])

def main():maintained.main(workflow=sys.modules[__name__])
if __name__=='__main__':main()
