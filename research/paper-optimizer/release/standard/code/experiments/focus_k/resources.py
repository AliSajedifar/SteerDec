"""Explicit preprovisioned current-runtime entry point; never installs or warms up."""
from pathlib import Path
from steerdec.weighted_representation import require
from steerdec.weighted_pair_export import sha
from steerdec.lexical_ablation_spec import read
from steerdec.graph_reference_delivery import setup_accounting
from steerdec.v3_focus_provider import client_for_focus
from .model import registered_profile, qualification, check_runtime, accounting_for, native_gate, ROOT

def pinned_existing_runtime(config):
    """Return a factory for an owner-provisioned, already running pinned runtime.

    Config references the existing runtime root and actual setup observation.
    No qualification is inferred from a model name, version string or GPU label.
    """
    require(set(config)=={'runtime_root','runtime_observation'},'PINNED_RESOURCE_CONFIG')
    def factory(profile,runtime,k,arm_root,observation_root):
        from .runner import exact
        check_runtime(runtime)
        require(qualification(profile)!='UNQUALIFIED','UNQUALIFIED_MODEL_PROFILE')
        base=registered_profile();_,reference=base.validate_assets(ROOT)
        local=Path(config['runtime_root']).resolve()
        observation=Path(config['runtime_observation']).read_bytes();actual=read(config['runtime_observation'])
        require(actual.get('runtime_repair_binding')==runtime and actual.get('binary_sha256')==runtime['artifact_sha256'] and
                actual.get('downstream_transport_patch') is True and not actual.get('scripted_only'), 'ACTUAL_PINNED_RUNTIME_OBSERVATION')
        require(sha(Path(actual['binary']).read_bytes())==runtime['artifact_sha256'],'RUNTIME_BINARY_IDENTITY')
        native_inventory=actual.get('native_payload_sha256',{})
        require(native_inventory,'RUNTIME_NATIVE_INVENTORY_REQUIRED')
        libs=local/'runtime/0.33.3/lib/ollama'
        for name,h in native_inventory.items():
            p=(libs/name).resolve();require(p.is_relative_to(libs.resolve()) and sha(p.read_bytes())==h,'RUNTIME_NATIVE_ASSET_IDENTITY')
        exact(arm_root/'runtime.json',observation)
        # The existing client performs before/after metadata identity checks and
        # native response reconciliation for each exact stateless request.
        client=client_for_focus(allow_live=True,http_timeout=profile.value['runtime']['transport_timeout_seconds'])
        token_out=arm_root/'tokenizer-observation';token_out.mkdir(exist_ok=True)
        # Interrupted setup is closed by runner STARTED.json, never rerun here.
        original=setup_accounting(client,local,token_out)
        try:
            accounting=accounting_for(profile,original.tokenizer,reference,
                {c['request_file']:(ROOT/'tokenizer'/c['request_file']).read_bytes() for c in reference['calibrations']})
            converter=ROOT/profile.value['native']['converter']
            prior=arm_root/'native/capability.json'
            gate=native_gate(profile,converter,accounting.tokenizer,arm_root/'native',focus_k=k,
                recorded=read(prior) if prior.exists() else None)
            return client,accounting,gate,accounting.tokenizer.close
        except BaseException:
            original.tokenizer.close();raise
    return factory
