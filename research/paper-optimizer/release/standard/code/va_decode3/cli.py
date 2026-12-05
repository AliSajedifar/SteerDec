"""Three isolated no-format calls through the maintained fixed-K runner."""
import sys
from pathlib import Path
from va.common import ROOT,read,raw,sha,require
from va_k12 import cli as maintained
from va_k12.profile import prepare as consume,check
from . import protocol
from .protocol import CONDITION,REVISION,NAMES,ROOT_ID,ORDER
provider=maintained.provider
decoded_final=protocol.decoded_final

def initialize(root,e,*resources,fixed_k):
    name=Path(root).parent.name.rsplit('-K',1)[0]
    subject=next(s for s in read(ROOT/'batch/PLAN.json')['subjects'] if s['subject']==name)
    control=maintained.bound(subject['control'])
    return protocol.run(root,e,*resources,fixed_k=fixed_k,control=control)
def prepare(*args,**kwargs):return consume(*args,**kwargs,protocol=protocol)
def export(*args,**kwargs):
    from .report import export as f
    return f(*args,**kwargs)
def evaluate(*args,**kwargs):
    from .evaluate import evaluate as f
    return f(*args,**kwargs)
def spec(subject,k,e):
    return dict(maintained.spec(subject,k,e),version=REVISION,condition=CONDITION,initializer_starts=1,total_starts=1,shared_correction=0,output_policy=REVISION,control_sha256=subject['control']['sha256'])
def validate(plan):
    require((plan['condition'],plan['version'],plan['batch_id'])==(CONDITION,REVISION,ROOT_ID),'DECODE_PLAN')
    require([s['subject'] for s in plan['subjects']]==plan['subject_order']==NAMES and [(c['subject'],c['fixed_k']) for c in plan['cells']]==ORDER,'DECODE_THREE_K3_CELLS')
    require((plan['ordinary_starts'],plan['maximum_project_starts'],plan['R2_starts'])==(3,3,0) and plan['correction_starts']==0,'DECODE_LIMITS')
    require(plan['automatic_selection'] is False and plan['automatic_followup'] is False,'DECODE_NO_FOLLOWUP')
    require(all(c['id']==c['subject']+'-K03' and c['ordinary_starts']==c['maximum_starts']==1 for c in plan['cells']),'DECODE_CELL_LIMITS')
    require(plan['pins']==dict(model='qwen2.5:14b',gpu='NVIDIA L4',seed=1730,temperature=.2,num_ctx=32768,num_predict=4096),'DECODE_PINS')
    require(len(plan['all_ten_retained'])==10 and 'foodfrenzy' in plan['all_ten_retained'],'DECODE_TEN')
    for s in plan['subjects']:
        require(sha((ROOT/s['descriptor_member']).read_bytes())==s['descriptor_sha256'],'DECODE_DESCRIPTOR')
        e=maintained.bound(s['evidence']);q=maintained.bound(s['qualification']);control=maintained.bound(s['control']);refs=maintained.bound(s['references'])
        b=protocol.check_control(control,e);require(b['descriptor_sha256']==s['descriptor_sha256'],'DECODE_CONTROL_DESCRIPTOR')
        require(q['status']=='PASS' and q['condition']==CONDITION and q['version']==REVISION and q['evidence_sha256']==sha(raw(e)) and q['control_sha256']==sha(raw(control)),'DECODE_QUALIFICATION_BINDING')
        require(q['receipt']['request_sha256']==sha(raw(protocol.request(e,3,control=control))) and q['receipt']['provider_format_present'] is False and q['receipt']['identical_rendered_text_and_tokens'],'DECODE_EXACT_REQUEST_RECEIPT')
        require(all(sha((ROOT/n).read_bytes())==h for n,h in q['source_files'].items()),'DECODE_QUALIFIED_SOURCE')
        require(e['representation']['envelope_sha256']==sha(e['text'].encode()) and list(e['owner_aliases'])==sorted(e['owner_aliases']),'DECODE_ENVELOPE')
        check(e,3);require(refs['ordinary_total3']==control,'DECODE_REPORT_CONTROL')
    return plan
def run(plan,root,output,runtime,*,resume=False):return maintained.run(plan,root,output,runtime,resume=resume,workflow=sys.modules[__name__])
def main():
    # Explicit CPU-only sidecar route; generation/resume rules are unchanged.
    if len(sys.argv)>1 and (sys.argv[1]=='evaluate-saved' or (sys.argv[1]=='export' and '--evaluation-sidecar' in sys.argv)):
        import argparse
        from va.common import save
        p=argparse.ArgumentParser();p.add_argument('mode');p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
        p.add_argument('--source-root',type=Path,default=ROOT);p.add_argument('--evaluation-sidecar',type=Path);p.add_argument('--plan');p.add_argument('--runtime');a=p.parse_args()
        sidecar=a.evaluation_sidecar or a.output/'POST_RUN_SAVED_STATE_EVALUATION.json'
        if a.mode=='export':require(sidecar.is_file(),'DECODE_SIDECAR_REQUIRED_FOR_REPORT_ONLY_EXPORT')
        old=read(sidecar) if sidecar.exists() else None
        result=evaluate(a.root,read(a.root/'BATCH_PLAN.json'),saved_output=sidecar,source_root=a.source_root,parent_binding=old['saved_state_binding']['parent'] if old else None)
        from .report import export as report_export
        exported=report_export(a.root,a.output,saved_evaluation=result);save(a.output/'OWNER_RESULT.json',exported);print(raw(exported).decode());return
    maintained.main(workflow=sys.modules[__name__])
if __name__=='__main__':main()
