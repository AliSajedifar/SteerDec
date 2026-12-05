"""Frozen pre-run pilot settings and canonical credential-free serialization."""
from dataclasses import asdict, dataclass
import hashlib
import json
import math

MOCK_MODEL_MODE = 'pilot/mock_ollama_real_evaluation'
LIVE_MODEL_MODE = 'pilot/live_ollama_real_evaluation'
COMPARATOR_MODE = 'pilot/deterministic_real_evaluation'


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class PilotRuntime:
    model: str = 'qwen2.5:7b'
    temperature: float = 0.2
    num_ctx: int = 32768
    baseline_num_predict: int = 8192
    patch_num_predict: int = 2048
    baseline_seed: int = 1729
    patch_seed: int = 1730
    timeout_seconds: float = 180.0
    retry_delay_seconds: float = 0.25
    max_retries: int = 1

    def __post_init__(self):
        if self.model != 'qwen2.5:7b':
            raise ValueError('The pilot runtime is fixed to qwen2.5:7b')
        for name in ('num_ctx', 'baseline_num_predict', 'patch_num_predict'):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError(name + ' must be an explicit positive integer')
        for name in ('baseline_seed', 'patch_seed'):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) < 2**31-2:
                raise ValueError('Seeds must be nonnegative 31-bit integers')
        for name in ('temperature', 'timeout_seconds', 'retry_delay_seconds'):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(name + ' must be finite and nonnegative')
        if self.timeout_seconds == 0 or self.retry_delay_seconds > 1 or type(self.max_retries) is not int or self.max_retries not in (0, 1):
            raise ValueError('Timeout must be positive; at most one retry with <=1 second delay')

    def options(self, phase, slot):
        if phase not in ('baseline', 'patch') or type(slot) is not int or slot not in (0, 1):
            raise ValueError('Phase/slot outside the bounded pilot')
        return {'temperature': self.temperature, 'num_ctx': self.num_ctx,
                'num_predict': self.baseline_num_predict if phase == 'baseline' else self.patch_num_predict,
                'seed': self.baseline_seed if phase == 'baseline' else self.patch_seed + slot}

    def to_dict(self):
        return asdict(self)
