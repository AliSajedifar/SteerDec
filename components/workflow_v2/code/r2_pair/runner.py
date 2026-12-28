"""Outer sequential campaign; original R2 owns each independent arm ledger."""
from pathlib import Path
from time import perf_counter
from .common import ROOT,read,raw,sha,exact,require
from .loader import load_arm
from .runtime_support.diagnostics import exception_chain,safe_text
from steerdec.v3_journal import writer_lock
from steerdec import verifier_refinement as engine
from .observational import Observations,saved_timings

def run_pair(manifest,root,*,resume=False,provider_factory=None,source=ROOT,arm_loader=load_arm,release_provider=True,export_mode="full"):
    require(not manifest.get('maintenance_stage_only'),'MAINTENANCE_STAGE_ONLY_NO_DISPATCH')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    with writer_lock(root/'outer.lock'):
        marker=root/'PAIR.json'
        if marker.exists():require(resume,'Existing pair: set explicit RESUME_SAME_PAIR=True; no state reset')
        else:require(not any(p.name!='outer.lock.lock' for p in root.iterdir()),'New pair root must be empty')
        exact(marker,manifest)
        observations=Observations(root)
        bundles={};receipts={}
        with observations.segment('import_setup'):
            for row in manifest['arms']:
                bundle,receipt=arm_loader(manifest,row,source);bundles[row['arm_id']]=bundle;receipts[row['arm_id']]=receipt
                exact(root/'imports'/(row['arm_id']+'.json'),receipt)
        resources=None;states={};failure=None;timings=[]
        try:
            for ordinal,row in enumerate(manifest['arms'],1):
                aid=row['arm_id'];folder=root/'arms'/aid;bundle=bundles[aid]
                if (folder/'campaign.jsonl').exists():
                    _,old=engine.read_journal(folder/'campaign.jsonl')
                    require(old['binding']==bundle['binding'],'Arm resume binding changed')
                    if old['status']=='COMPLETE':
                        states[aid]=old
                        if old.get('stop'):failure={'arm':aid,'stop':old['stop']};break
                        continue
                if resources is None:
                    require(provider_factory is not None,'Owner provider required for open work')
                    with observations.segment('shared_setup'):
                        resources=provider_factory()
                client,accounting,native,quiesce=resources[:4]
                with observations.segment('arm_wall_including_CPU_IO_provider',arm=aid,order=ordinal):
                    state=engine.run(bundle,folder,client,accounting,native=native,quiesce=quiesce)
                states[aid]=state
                if state.get('stop') or state['status']!='COMPLETE':failure={'arm':aid,'stop':state.get('stop'),'status':state['status']};break
        except BaseException as exc:
            failure=dict(error=type(exc).__name__,detail=safe_text(exc),exception_chain=exception_chain(exc),
                provisioning=getattr(exc,'r2_provisioning_diagnostics',None))
        finally:
            if resources and release_provider:
                try:
                    with observations.segment('cleanup'):resources[3]()
                except Exception as exc:timings.append(dict(scope='cleanup_error',secondary=True,exception_chain=exception_chain(exc)))
        # Always publish the confirmed endpoints, including not-started arms.
        from .report import export
        with observations.segment('aggregate_export') as packaging:
            snapshot = saved_timings(root)
            # Only this exact live segment is necessarily open inside its own
            # export. A previous interrupted packaging span remains unknown.
            for span in snapshot:
                if (span.get('invocation_id'), span.get('segment')) == (packaging['invocation_id'], packaging['segment']):
                    require(span['scope'] == 'aggregate_export' and span['duration_status'] == 'UNKNOWN_NO_END'
                            and span['started_at'] == packaging['started_at'], 'EXPORT_TIMING_BINDING')
                    span.update(status='PACKAGING_IN_PROGRESS', duration_status='OPEN_AT_ARCHIVE_CUTOFF')
            result=export(manifest,root,bundles,receipts,failure,timings+snapshot,source=source,export_mode=export_mode)
        return result
