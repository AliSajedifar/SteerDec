"""Outer completion contract for the unchanged pre-Maker delegation."""
from pathlib import Path
import datetime
from bundle_runtime import verify, completion_reader, need, sha, read


def execute(args, *, intent=None, specification=None):
    import pre_maker_intent as pre
    import pre_maker_spec as spec
    delegated = (specification is None and (intent is None or not intent.strip())) or (
        specification is not None and spec.empty(specification))
    need(intent is None or specification is None, 'CHOOSE_TEXT_OR_STRUCTURED_INPUT')
    if not delegated:
        return pre.execute(args, intent=intent, specification=specification)
    # The frozen runner already requires a fresh namespace. Enforce that before
    # delegation too; a stale seal can never bless an earlier/failed invocation.
    out = Path(args.out)
    need(not out.exists(), 'FRESH_OUTPUT_NAMESPACE_REQUIRED')
    invocation = dict(started_UTC=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      descriptor_sha256=sha(args.descriptor), config_sha256=sha(args.config))
    answer = pre.execute(args, intent=intent, specification=specification)
    # Exceptions propagate untouched. This check occurs only after normal return.
    result = completion_reader().completion(out, args.descriptor)
    need(sha(args.descriptor) == invocation['descriptor_sha256'] and sha(args.config) == invocation['config_sha256'],
         'CURRENT_INVOCATION_INPUT_CHANGED')
    barrier = read(out / 'ALL_OUTPUTS_SEALED.json')
    need(barrier['started_UTC'] >= invocation['started_UTC'], 'STALE_COMPLETION')
    from single_adapter import authenticate
    auth = authenticate(args.descriptor, out / 'current_monolith', 'current_monolith')
    from global_k54.common import digest
    method = read(out / 'METHOD_FREEZE.json')
    need(method['config_sha256'] == digest(read(args.config)) and
         method['runs'] == [dict(run_id='current_monolith', pass_name='primary')], 'CURRENT_INVOCATION_METHOD_MISMATCH')
    return dict(status='BASELINE_SEALED_SUCCESS', completion=result, invocation=invocation,
                scientific_behavior='UNCHANGED_FROZEN_DELEGATION', delegated_return=answer)
