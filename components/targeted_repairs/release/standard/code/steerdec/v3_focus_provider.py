"""Single-use focus policy on the existing fail-closed native Ollama transport."""
from time import perf_counter

from .pilot_model_replay_provider import ReplayOllamaClient, completion_failure_status
from .pilot_runtime import PilotRuntime
from .v3_focus_public import MODEL, INTERFACE_VERSION, PublicContext, render, parse_response


def client_for_focus(*, allow_live=False, transport=None, http_timeout=900):
    # Original native provider defaults and explicit diagnostic HTTP override.
    # No transport retries for this diagnostic: at most four generation attempts.
    settings=PilotRuntime(max_retries=0).to_dict()
    return ReplayOllamaClient(settings,MODEL,allow_live=allow_live,transport=transport,
                              transport_timeout_seconds=http_timeout)


class FocusModelPolicy:
    def __init__(self,client,record,expected_digest):
        if client.model!=MODEL: raise ValueError('No automatic model substitution')
        self.client,self.expected_digest=client,expected_digest
        self.generation_starts=0
        def durable_record(event,**fields):
            record(event,**fields)
            if event=='transport_start': self.generation_starts+=1
        self.record=durable_record
        self.used=set()

    def choose_focus(self,public_context):
        if type(public_context) is not PublicContext: raise ValueError('PublicContext only')
        identity=public_context.identity
        if identity in self.used: raise ValueError('Repeated context; no replacement logical sample')
        if len(self.used)>=4: raise ValueError('Four logical calls already consumed')
        rendered=render(public_context)
        self.used.add(identity)  # failures consume the slot too
        self.record('focus_logical_start',public_context_id=identity,
                    parent_state_id=public_context.data['parent_state_id'],payload=rendered.payload)
        start=perf_counter()
        completion=self.client.complete(rendered,'focus:'+identity,self.record,expected_digest=self.expected_digest)
        facts={'interface_version':INTERFACE_VERSION,'provider_status':completion.status,'model_seconds':perf_counter()-start,
            'usage':completion.usage,'physical_generation_requests':len(completion.details['physical_requests']),
            'completion_details':completion.details,'proposal_origin':self.client.origin,
            'observed_focus_capability':False}
        if not completion.usable:
            return {'status':'provider_failure','failure_kind':completion_failure_status(completion),
                    'focus':None,**facts}
        try: proposal=parse_response(completion.content,public_context)
        except (ValueError,TypeError,RecursionError) as exc:
            return {'status':'malformed','reason':str(exc),'focus':None,**facts}
        return {'status':'abstention' if proposal.abstain else 'valid',
                'focus':proposal,'observed_focus_capability':True,
                **{k:v for k,v in facts.items() if k!='observed_focus_capability'}}
