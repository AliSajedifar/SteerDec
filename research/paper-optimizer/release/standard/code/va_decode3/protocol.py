"""Explicit output-policy ablation; no schema installed for this generation."""
import copy,sys
from va.common import raw,sha,require,decode
from va.initializer import Request as NativeRequest,template
from va_total3.protocol import validate,decoded_final,check,NAMES

CONDITION='VA-B6-OUTPUT-CONSTRAINT-ABLATION-1'
REVISION='saved-ordinary-minus-format-v1'
ROOT_ID='va-b6-decode3-1730-v1'
ORDER=[(n,3) for n in NAMES]
MAX_CALLS=1
CHOICE='SAVED_ORDINARY_REQUEST_MINUS_FORMAT_K03'
TRANSFORMATION='Strict JSON decode and exact bound owner-key lookup only. No order gate, extraction, repair, owner change or fallback.'

def check_control(control,e=None):
    b=control['binding'];r=control['request']
    require(b['binding_sha256']==sha(raw({k:v for k,v in b.items() if k!='binding_sha256'})),'DECODE_CONTROL_BINDING')
    require(b['condition']=='VA-B6-TOTAL-OWNER-SLOTS-1' and b['subject'] in NAMES and b['fixed_k']==3 and b['ordinal']==1 and b['label']=='PARTITION','DECODE_ORDINARY_K03_ONLY')
    require(sha(raw(r))==b['request_sha256'] and sha(control['raw_response'].encode())==b['raw_response_sha256'],'DECODE_CONTROL_EXACT_BYTES')
    require(set(r)=={'format','model','system','prompt','options','stream','truncate','shift','keep_alive'},'DECODE_CONTROL_PROVIDER_FIELDS')
    require(type(r['format']) is dict and r['options']==dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=4096),'DECODE_PINNED_CONTROL')
    if e is not None:
        check(e,3);require(sha(raw(e))==b['evidence_sha256'],'DECODE_CONTROL_EVIDENCE')
        require(r['prompt'].split('SHARED SOURCE ENVELOPE\n')[1]==e['text'],'DECODE_SAVED_ENVELOPE')
    return b

def request(e,k,corr=None,*,control):
    require(k==3 and corr is None,'DECODE_ONE_K3_CALL_NO_CORRECTION');check_control(control,e)
    payload=copy.deepcopy(control['request']);del payload['format'];return payload

class Request(NativeRequest):
    """Reuse all pinned identity/context guards without task schema conversion."""
    def __init__(self,payload,accounting,*,control):
        b=check_control(control);expected={k:v for k,v in control['request'].items() if k!='format'}
        require(raw(payload)==raw(expected) and 'format' not in payload,'DECODE_ONLY_FORMAT_REMOVED')
        self.payload=payload;self.accounting=accounting;self.reserve=4096;self.binding=sha(raw(payload))
        rendered=template(payload);control_text=template(control['request']);self.ids=accounting.tokenizer.encode(rendered)
        control_ids=accounting.tokenizer.encode(control_text)
        require(rendered==control_text and self.ids==control_ids and len(self.ids)==b['input_tokens'],'DECODE_NATIVE_CONTROL_TOKEN_MISMATCH')
        self.receipt=dict(policy=REVISION,input_tokens=len(self.ids),control_input_tokens=len(control_ids),saved_control_input_tokens=b['input_tokens'],input_limit=28672,output_reserve=4096,
            system_prompt_utf8_bytes=len((payload['system']+payload['prompt']).encode()),request_sha256=self.binding,control_binding=b,
            tokenizer_identity=accounting.identity,rendered_text_sha256=sha(rendered.encode()),rendered_token_ids_sha256=sha(raw(self.ids)),
            identical_rendered_text_and_tokens=True,provider_format_present=False,task_schema_conversion='NOT_APPLICABLE_EXPLICIT_TREATMENT',
            output_policy='No provider format, grammar or JSON mode; unconstrained generation behavior untested until owner execution',effective_settings_observed=None)
        self.verify('qwen2.5:14b')

def make_request(payload,accounting,native,*,control):return Request(payload,accounting,control=control)
def correction(*args,**kwargs):raise ValueError('DECODE_CORRECTION_NOT_AUTHORIZED')
def lineage(*,control):return dict(output_policy=REVISION,saved_ordinary_control=control['binding'],correction_allowance=0)
def diagnostics(body,e,k,row=None):
    from .observations import diagnose
    return diagnose(body,e,k,row)
def run(root,e,client,accounting,native,*,fixed_k,control):
    from va_k12.protocol import run as maintained
    check_control(control,e)
    return maintained(root,e,client,accounting,native,fixed_k=fixed_k,protocol=sys.modules[__name__],request_context=dict(control=control))
