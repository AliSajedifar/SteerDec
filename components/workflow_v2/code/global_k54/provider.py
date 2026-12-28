"""Maker setup with explicit calibrated inputs and the original model guard."""
from .common import read, require


def provider(local, output, *, calibration=None):
    from pathlib import Path
    from workflow_calibration import load
    if calibration is None:
        calibration = load(Path(__file__).resolve().parents[1])
    from r2_pair.runtime_support import runtime
    from r2_pair.runtime_support.profile import PROFILE
    from r2_pair.runtime_support.admission import admit_gpu
    from b6_q25_rc1 import guard as model

    model.profile(PROFILE)
    model.historical()
    resources = runtime.Resources(local, output)
    try:
        guard = model.Guard(resources)
        admission = admit_gpu(resources.diagnostics)
        require(admission['selected'][0].strip() == 'NVIDIA L4', 'PINNED_L4_REQUIRED')
        model.profile(PROFILE)
        prepared = resources.prepare_cuda(admission=admission)
        # Inspect the exact pinned manifest before Resources.ensure can fetch
        # any layer. The original installer rechecks the same manifest digest.
        path = runtime.acquire_exact_manifest(prepared['models'], resources.diagnostics)
        weights = [x for x in read(path)['layers'] if x.get('mediaType') == 'application/vnd.ollama.image.model']
        lock = model.lock()
        model.check(len(weights) == 1 and weights[0]['digest'] == 'sha256:' + lock['model_weight_sha256']
                    and weights[0]['size'] == lock['model_weight_bytes'], 'DOWNLOAD_MANIFEST_WEIGHT')
        resources.ensure()
        guard.disk(full=True)
        model.profile(PROFILE)
        resources.load_and_verify()
        actual = guard.live(full=True)
        return resources, guard, calibration.accounting(resources.gate.vocab), actual
    except BaseException as exc:
        try:
            resources.close()
            exc.steerdec_cleanup = dict(cleanup='COMPLETE')
        except BaseException as cleanup:
            exc.steerdec_cleanup = dict(cleanup='FAILED', cause=str(cleanup))
            exc.add_note('Provider cleanup failed: ' + str(cleanup))
        raise
