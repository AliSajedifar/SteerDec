"""Read saved request receipts without treating byte-rejected tokens as zero."""
import argparse,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'code'))
from va.request_preparation import diagnostic_tokens

def summarize(request):
    sizing=request['sizing'];audit=request.get('audit',request.get('projection_audit',{}))
    rows=sizing['measurements']
    counts=[diagnostic_tokens(r) for r in rows]
    return dict(schema='optimizer-request-diagnostic-summary-v2',
        final_input_tokens=counts[-1],uncounted_byte_nonfit_trials=sum(n is None for n in counts),
        trial_tokens=counts,trial_tokens_are_not_issued_usage=True,effective_policy=audit.get('effective_source_policy'),
        coverage=audit.get('bounded_source',{}).get('coverage'),preparation=audit.get('exact_preparation'))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('request',type=Path);a=p.parse_args()
    print(json.dumps(summarize(json.loads(a.request.read_bytes())),indent=2))
