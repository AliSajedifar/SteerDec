"""Required seed binding for the VA-MAIN-V1 experiment derivative only."""
import os
REVISION='VA_MAIN_V1_SEED_0_4_REQUIRED_V1'
def repetition_seed():
    value=os.environ.get('STEERDEC_MAIN_REPETITION_SEED')
    if value not in ('0','1','2','3','4'):
        raise ValueError('VA_MAIN_EXPLICIT_REPETITION_SEED_0_TO_4_REQUIRED')
    return int(value)
