"""Exact pinned-tokenizer preflight; serialization fixtures are never scientific seeds."""
from .binding import raw,sha,require
from . import stability, completion
from va.initializer import template

def initial(e,cell,accounting):
    stability.supported(e)
    p=stability.initial_payload(e,cell)
    rendered=template(p);tokens=len(accounting.tokenizer.encode(rendered))
    # A complete compact serialization witness only. Never dispatch or score it.
    hs=list(e['components']);rows=[dict(name='Serialization fixture',responsibility='Output feasibility only',members=hs[i::12]) for i in range(12)]
    witness=raw(dict(services=rows)).decode().rstrip('\n')
    output_tokens=len(accounting.tokenizer.encode(witness))
    body_bytes=len((p['system']+p['prompt']).encode())
    deficits=dict(input_tokens=max(0,tokens-24576),input_bytes=max(0,body_bytes-131072),output_tokens=max(0,output_tokens-8192))
    fits=not any(deficits.values())
    row=dict(subject=cell['subject'],N=len(hs),positive_nonself_pairs=len(e['edges']),input_tokens=tokens,
        input_bytes=body_bytes,rendered_bytes=len(rendered.encode()),input_token_limit=24576,input_byte_limit=131072,
        context_limit=32768,output_reserve=8192,compact_output_fixture_tokens=output_tokens,
        compact_output_fixture_bytes=len(witness.encode()),deficits=deficits,
        status='ELIGIBLE' if fits else 'CAPACITY_BLOCKED_NOT_QUALIFIED',
        request_sha256=sha(raw(p)),type_map_sha256=sha(raw(e['components'])),evidence_sha256=sha(raw(e)),
        output_scope='Literal complete 12-service serialization feasibility only; no chosen baseline or generation guarantee',
        unchanged_evidence=True,no_truncation=True,exposure=e['exposure'])
    if fits:completion.Request(p,'initial',accounting)
    return p,row,witness
