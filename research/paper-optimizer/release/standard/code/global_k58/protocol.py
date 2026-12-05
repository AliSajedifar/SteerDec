from va.main_seed import repetition_seed
"""New exact K prompt, inherited validated scalar response and concern protocol."""
from global_k57.protocol import capacity,dispatch,k_result,terms_result,page_plan
from .profile import render
from .prompts import K_SYSTEM,K_PREFIX

def k_payload(profile):
 schema=dict(type='object',required=['k'],additionalProperties=False,properties=dict(k=dict(type='integer',enum=profile['header']['domain']['allowed_K'])))
 return dict(model='qwen2.5:14b',system=K_SYSTEM,prompt=K_PREFIX+render(profile),format=schema,stream=False,truncate=False,shift=False,keep_alive='30m',options=dict(num_ctx=32768,num_predict=128,temperature=0.0,seed=repetition_seed()))
