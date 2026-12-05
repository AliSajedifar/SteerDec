"""Profile injection and technical identity; never grants execution allowance."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import json
from steerdec.lexical_ablation_model import ModelProfile, ProfileAccounting
from steerdec.weighted_representation import require
from steerdec.v3_turbomq import fingerprint
from steerdec.weighted_pair_export import sha

ROOT = Path(__file__).resolve().parents[2]

def seeded(profile, seed):
    value = profile.value
    value['options']['seed'] = seed
    return ModelProfile.from_dict(value)

def technical_identity(profile):
    """Only the generation seed is factored out; old identities are never forged."""
    value = profile.value
    value['options'].pop('seed')
    return fingerprint(value)

def registered_profile():
    p = ModelProfile.from_dict(json.loads((ROOT/'steerdec/lexical_profiles/current-v1.json').read_bytes()))
    p.require_live_qualification()
    return p

def qualification(profile):
    return ('REGISTERED_TECHNICAL_FACTORS_SEED_ONLY' if
            technical_identity(profile) == technical_identity(registered_profile()) else 'UNQUALIFIED')

def runtime_profile():
    # This is the qualified binary record only. No previous phase/allowance is read.
    return json.loads((ROOT/'transport_phase/RUNTIME.json').read_bytes())

def check_runtime(value):
    require(value == runtime_profile() and value['qualification'] == 'PASS', 'UNQUALIFIED_RUNTIME_IDENTITY')

def accounting_for(profile, tokenizer, reference, evidence):
    base = registered_profile()
    require(technical_identity(profile) == technical_identity(base), 'UNQUALIFIED_ACCOUNTING_FACTORS')
    original = ProfileAccounting(base, tokenizer, reference, evidence)
    # Reuse calibration facts only after exact template/tokenizer/native/runtime equality.
    # No historical request/hash or saved receipt is relabeled.
    original.profile = profile
    original.profile_identity = profile.identity
    original.identity = {**tokenizer.identity, 'profile_identity':profile.identity,
                         'calibration_profile_identity':base.identity,
                         'technical_identity':technical_identity(profile)}
    return original

@dataclass(frozen=True)
class ProfileBase:
    original: object
    profile: ModelProfile

    @property
    def base(self): return self.original.base
    @property
    def reference_json(self): return self.original.reference_json
    @property
    def trace_json(self): return self.original.trace_json
    @property
    def construction_seconds(self): return self.original.construction_seconds
    @property
    def payload(self):
        p = self.original.payload
        return self.profile.build_request(p['system'], p['prompt'], p['format'])
    def verify(self, model):
        require(model == self.profile.model, 'PROFILE_MODEL_BINDING')
        result = self.original.verify('qwen2.5:14b')
        self.profile.verify_payload(self.payload)
        return {**result, 'payload_sha256':fingerprint(self.payload),
                'profile_identity':self.profile.identity,
                'original_renderer_payload_sha256':fingerprint(self.original.payload)}

class ControllerModel:
    def __init__(self, bundle):
        self.profile = ModelProfile.from_dict(bundle['settings']['model_profile'])
    def ready(self, client, accounting):
        p = self.profile
        require(client.model == p.model and client.settings.max_retries == 0 and
                client.transport_timeout == p.value['runtime']['transport_timeout_seconds'], 'PROFILE_PROVIDER_BINDING')
        require(accounting.verified and accounting.profile_identity == p.identity, 'PROFILE_ACCOUNTING_BINDING')
    def bind(self, base): return ProfileBase(base, self.profile)

def controller_model(bundle):
    from . import ARM_SCHEMA
    return ControllerModel(bundle) if bundle['settings'].get('schema') == ARM_SCHEMA else None

def native_gate(profile, converter, vocabulary, output, *, focus_k, recorded=None):
    """Existing native checks and finite transport guard, with seed-independent receipts."""
    from steerdec.focus_k_native import FocusNativeGate
    from steerdec.transport_phase import grammar_transport_guard
    require(qualification(profile) != 'UNQUALIFIED', 'UNQUALIFIED_NATIVE_PROFILE')
    base = registered_profile()
    class Gate(FocusNativeGate):
        def check(self, schema, universe, forbidden):
            receipt = super().check(schema, universe, forbidden)
            guard = grammar_transport_guard((self.output/receipt['grammar_member']).read_bytes())
            return {**receipt, 'profile_identity':profile.identity,
                    'capability_profile_identity':base.identity, 'transport':guard,
                    'runtime_profile':runtime_profile()}
    return Gate(converter, vocabulary, output, focus_k=focus_k,
                profile_identity=base.identity, recorded=recorded)
