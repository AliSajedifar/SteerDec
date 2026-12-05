from va.main_seed import repetition_seed
"""Medium-only byte policy and native, vocabulary-only request accounting.

No inference context, sampler, tensor load, token estimate, or tokenizer server.
The ctypes ABI is the provider-pinned llama.cpp b10760 llama_model_params.
"""
import ctypes as C
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter

from .llm_focus_interface import render, feedback, DECLARATION, VERSION
from .weighted_episode import own_history
from .weighted_episode_public import envelope
from .v3_turbomq import canonical_json, fingerprint
from .weighted_representation import require

POLICY = 'medium-envelope-131072-v1'
CAMPAIGN = 'medium-capacity-v1-focus-v11-seed1730'
ORDER = ('DayTrader', 'Solo')
INPUT_LIMIT = 30720
MODEL_DIGEST = '7cdf5a0187d5c58cc5d369b255592f7841d1c4696d45a8c8a9489440385b22f6'


class CapacityError(ValueError):
    def __init__(self, status, **facts):
        self.facts = {'status':status, **facts}
        super().__init__(canonical_json(self.facts))


def input_budget(count):
    if type(count) is not int or count < 1:
        raise CapacityError('TOKENIZER_EQUIVALENCE_UNRESOLVED', reason='missing exact native input count')
    if count > INPUT_LIMIT:
        raise CapacityError('TOKEN_CAPACITY_EXCEEDED', input_tokens=count, input_limit=INPUT_LIMIT,
                            num_ctx=32768, output_reserve=2048)
    return count


def template(payload, *, calibration_seed=None):
    expected_seed = repetition_seed() if calibration_seed is None else calibration_seed
    require(set(payload)=={'model','system','prompt','format','stream','truncate','shift','keep_alive','options'},
            'medium_stateless_generate_fields')
    require(payload['model']=='qwen2.5:14b' and payload['system'] and payload['prompt'] and
            payload['options']=={'temperature':.2,'num_ctx':32768,'num_predict':2048,'seed':expected_seed} and
            payload['stream'] is False and payload['truncate'] is False and payload['shift'] is False,
            'medium_model_options_unchanged')
    # Pinned /api/generate converts explicit system+prompt into two Messages.
    # The recorded Go template renders this exact branch (also equal to its
    # legacy System/Prompt branch). Schema is grammar, never prompt text.
    return '<|im_start|>system\n'+payload['system']+'<|im_end|>\n<|im_start|>user\n'+payload['prompt']+'<|im_end|>\n<|im_start|>assistant\n'


class ModelParams(C.Structure):
    _fields_ = [('devices',C.c_void_p),('tensor_buft_overrides',C.c_void_p),
        ('n_gpu_layers',C.c_int32),('split_mode',C.c_int),('load_mode',C.c_int),
        ('lazy_mode',C.c_int),('main_gpu',C.c_int32),('tensor_split',C.c_void_p),
        ('progress_callback',C.c_void_p),('progress_callback_user_data',C.c_void_p),
        ('kv_overrides',C.c_void_p),('vocab_only',C.c_bool),('check_tensors',C.c_bool),
        ('use_extra_bufts',C.c_bool),('no_host',C.c_bool),('no_alloc',C.c_bool),('load_mtp',C.c_bool)]


class NativeVocabulary:
    def __init__(self, library, vocabulary, binding):
        library,vocabulary=Path(library).resolve(),Path(vocabulary).resolve()
        require(hashlib.sha256(vocabulary.read_bytes()).hexdigest()==binding['vocabulary_sha256'],
                'TOKENIZER_EQUIVALENCE_UNRESOLVED:vocabulary_identity')
        self._handles=[]
        if os.name=='nt': self._handles.append(os.add_dll_directory(str(library.parent)))
        else:
            for name in ('libggml-base.so','libggml.so'):
                matches=sorted({p.resolve() for p in library.parent.glob(name+'*')})
                require(len(matches)==1,'TOKENIZER_EQUIVALENCE_UNRESOLVED:native_dependency:'+name)
                self._handles.append(C.CDLL(str(matches[0]),mode=C.RTLD_GLOBAL))
        lib=self.lib=C.CDLL(str(library))
        lib.llama_model_default_params.restype=ModelParams
        lib.llama_model_load_from_file.argtypes=[C.c_char_p,ModelParams]
        lib.llama_model_load_from_file.restype=C.c_void_p
        lib.llama_model_get_vocab.argtypes=[C.c_void_p];lib.llama_model_get_vocab.restype=C.c_void_p
        lib.llama_model_free.argtypes=[C.c_void_p]
        lib.llama_tokenize.argtypes=[C.c_void_p,C.c_char_p,C.c_int32,C.POINTER(C.c_int32),C.c_int32,C.c_bool,C.c_bool]
        lib.llama_tokenize.restype=C.c_int32
        params=lib.llama_model_default_params();params.vocab_only=True;params.n_gpu_layers=0
        # Deliberately no llama_init_from_model / decode / sampler call.
        self.model=lib.llama_model_load_from_file(os.fsencode(vocabulary),params)
        require(bool(self.model),'TOKENIZER_EQUIVALENCE_UNRESOLVED:native_vocabulary_load')
        self.vocab=lib.llama_model_get_vocab(self.model)
        self.identity={**binding,'native_library_sha256':hashlib.sha256(library.read_bytes()).hexdigest(),
                       'mechanism':'llama_tokenize; vocab_only; add_special=false; parse_special=true'}
        self.calls=0;self.seconds=0.
        from .exact_owned_cache import ExactMemo
        self._token_cache=ExactMemo(entries=16,byte_limit=16*1024*1024)
        self._token_generation=(os.getpid(),self.model,self.vocab,canonical_json(self.identity))

    def encode(self,text):
        generation=(os.getpid(),self.model,self.vocab,canonical_json(self.identity))
        if not self.model or generation!=self._token_generation:
            self._token_cache.clear()
            raise CapacityError('TOKENIZER_EQUIVALENCE_UNRESOLVED',reason='tokenizer closed or identity/generation changed')
        raw=text.encode('utf-8')
        cached=self._token_cache.get(raw)
        if cached is not None:return list(cached)
        start=perf_counter()
        # Capacity is only a buffer bound; the returned native count is authoritative.
        size=max(8,len(raw)+8);buf=(C.c_int32*size)()
        count=self.lib.llama_tokenize(self.vocab,raw,len(raw),buf,size,False,True)
        require(0<count<=size,'TOKENIZER_EQUIVALENCE_UNRESOLVED:native_tokenization')
        self.calls+=1;self.seconds+=perf_counter()-start
        import sys
        ids=tuple(buf[:count])
        cost=sys.getsizeof(raw)+sys.getsizeof(ids)+sum(map(sys.getsizeof,ids))+256
        self._token_cache.put(raw,ids,cost)
        return list(ids)

    def close(self):
        self._token_cache.clear()
        if self.model: self.lib.llama_model_free(self.model);self.model=None


class Accounting:
    def __init__(self, tokenizer, reference, evidence):
        self.tokenizer,self.reference=tokenizer,reference
        self.identity=tokenizer.identity
        self.verified=False;self.calibrations=[]
        for c in reference['calibrations']:
            raw=evidence[c['request_file']]
            require(hashlib.sha256(raw).hexdigest()==c['request_file_sha256'],'calibration_request_identity')
            p=json.loads(raw);text=template(p,calibration_seed=1730);ids=tokenizer.encode(text)
            full=tokenizer.encode(text+c['response'])
            require(len(ids)==c['prompt_eval_count'] and full==c['context'] and full[:len(ids)]==ids,
                    'TOKENIZER_EQUIVALENCE_UNRESOLVED:calibration_count_or_ids')
            self.calibrations.append({'request':c['request_file'],'input_tokens':len(ids),
                'full_context_ids_equal':True,'input_prefix_ids_equal':True})
        self.verified=True

    def measure(self,payload, *, enforce_envelope=True):
        if not self.verified: raise CapacityError('TOKENIZER_EQUIVALENCE_UNRESOLVED')
        if enforce_envelope: envelope(payload,POLICY)
        ids=self.tokenizer.encode(template(payload))
        return {'policy':POLICY,'input_tokens':len(ids),'input_limit':INPUT_LIMIT,'output_reserve':2048,
            'num_ctx':32768,'token_ids_sha256':fingerprint(ids),'tokenizer_identity':self.identity},ids


@dataclass(frozen=True)
class MediumPayload:
    base: object
    accounting: object

    @property
    def payload(self): return self.base.payload

    def verify(self,model):
        require(self.base.envelope_policy==POLICY,'medium_policy_required')
        verified=self.base.verify(model);facts,_=self.accounting.measure(self.payload)
        input_budget(facts['input_tokens'])
        return {**verified,'matched_token_accounting':facts}

    def reconcile(self,provider):
        facts,ids=self.accounting.measure(self.payload)
        count=input_budget(facts['input_tokens'])
        # Ollama 0.33.3 promptEvalCount() already adds cache_n + prompt_n.
        # Adding prompt_eval_cached_count again would double-count the prefix.
        require(type(provider.get('prompt_eval_count')) is int and provider['prompt_eval_count']==count,
                'provider_full_prompt_count_mismatch')
        cached=provider.get('prompt_eval_cached_count')
        require(cached is None or type(cached) is int and 0<=cached<=count,'provider_cached_count_invalid')
        require(not provider.get('truncated') and provider.get('done_reason')!='length','provider_truncation_evidence')
        response=provider.get('response');require(type(response) is str,'provider_response_missing')
        context=provider.get('context')
        expected=self.accounting.tokenizer.encode(template(self.payload)+response)
        require(type(context) is list and context==expected and context[:count]==ids,'provider_context_ids_mismatch')
        return {'status':'MATCHED','input_tokens':count,'cached_tokens_included':cached,
                'context_ids_equal':True,'tokenizer_identity':self.identity}

    @property
    def identity(self): return self.accounting.identity


class MediumProfile:
    def __init__(self,project,accounting):
        require(project in ORDER,'medium_project_only')
        self.project,self.accounting=project,accounting
        self.view_seconds=0.;self.renderer=self

    def verify(self):
        require(type(self) is MediumProfile and self.accounting.verified,'TOKENIZER_EQUIVALENCE_UNRESOLVED')

    @property
    def declaration(self):
        return {**DECLARATION,'campaign_id':CAMPAIGN,'project_order':[self.project],
            'total_generation_starts':3,'system_prompt_utf8_byte_limit':131072,'envelope_policy':POLICY,
            'graph_origin':'new_same_P0_control','claim':'Bounded medium transfer; unchanged scientific behavior'}

    @property
    def identity(self):
        return {'input_interface':VERSION,'campaign_id':CAMPAIGN,'project':self.project,
                'envelope_policy':POLICY,'tokenizer_identity':self.accounting.identity}

    def render_attempt(self,public,info):
        start=perf_counter()
        try:
            result=MediumPayload(render(public,own_history(info),feedback(info),policy=POLICY),self.accounting)
            result.verify('qwen2.5:14b')  # called before reservation fsync and provider dispatch
            return result
        finally:self.view_seconds+=perf_counter()-start
