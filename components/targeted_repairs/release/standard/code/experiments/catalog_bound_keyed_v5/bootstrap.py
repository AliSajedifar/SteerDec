"""Notebook launcher. Source extraction is embedded separately and hash-bound."""
def execute_catalog_bound_keyed_v5(expected_input_sha256,input_filename,*,local_root,local_runtime=None,resume=False):
    from pathlib import Path
    import datetime,hashlib,importlib,importlib.metadata,json,subprocess,sys,uuid,zipfile,traceback
    from google.colab import drive,files
    folder=Path(local_root)
    if folder.name!='V5-l4-executable-repair-2718':
        return dict(status='ROOT_IDENTITY_STOP',root=str(folder),reason='This pair is bound only to the V5 executable-repair seed2718 root. Preserve every earlier root.')
    diagnostics=None
    local=Path(local_runtime) if local_runtime is not None else Path('/content/steerdec-catalog-bound-keyed-v5-single14b-l4-runtime')
    output=folder.parent/'V5-audited-results'/folder.name/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:8])
    try:
        drive.mount('/content/drive')
        if folder.exists() and not resume:
            return dict(status='EXISTING_ROOT_STOP',root=str(folder),reason='Root exists. Nothing was overwritten or resumed. Preserve the root; explicit recovery is permitted only for an unchanged admitted pair and a recoverable interruption.')
        output.mkdir(parents=True,exist_ok=False)
        archive=folder.parent/input_filename
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=expected_input_sha256:raise ValueError('NOTEBOOK_INPUT_BINDING_MISMATCH')
        code,meta=extract_source(archive,local/'verified-source',max_archive_bytes=500_000_000)
        if meta['default_enabled'] is not True or meta['experiment']!='initializer-catalog-bound-keyed-v5-executable-repair':raise ValueError('ENABLED_QUALIFIED_V5_PAIR_REQUIRED')
        for name in list(sys.modules):
            if name in ('steerdec','experiments') or name.startswith(('steerdec.','experiments.')):del sys.modules[name]
        sys.path.insert(0,str(code));importlib.invalidate_caches()
        from experiments.catalog_bound_keyed_v5.diagnostics import Diagnostics,environment_failure,safe_text
        diagnostics=Diagnostics(output)
        dependencies=['numpy>=1.24','javalang==0.13.0','matplotlib','zstandard==0.23.0']
        missing=[]
        for name in ('numpy','javalang','matplotlib','zstandard'):
            try:
                version=importlib.metadata.version(name)
                okay=version=='0.13.0' if name=='javalang' else version=='0.23.0' if name=='zstandard' else tuple(int(v) for v in version.split('.')[:2])>=(1,24) if name=='numpy' else True
            except importlib.metadata.PackageNotFoundError:okay=False
            if not okay:missing.append(name)
        if missing:
            diagnostics.subprocess('DEPENDENCY_INSTALL',[sys.executable,'-m','pip','install','--disable-pip-version-check',*dependencies],timeout=600)
        from experiments.catalog_bound_keyed_v5.host import hosted_run
        print('V5: verifying pinned runtime, then exactly two non-project capability calls. Conditional project stages follow only if both pass.',flush=True)
        result=hosted_run(archive,folder,output,local_runtime=local/'pinned-runtime',resume=resume,diagnostics=diagnostics)
    except (Exception,KeyboardInterrupt) as exc:
        output.mkdir(parents=True,exist_ok=True)
        # When verified source is available, preserve every charged ledger record.
        try:
            from experiments.catalog_bound_keyed_v5.host import load_pair
            from experiments.catalog_bound_keyed_v5.failure import export_failure
            from experiments.catalog_bound_keyed_v5.contract import decode,identity
            study,_,_,_=load_pair(archive)
            claim=decode((folder/'ROOT_CLAIM.json').read_bytes())
            if claim['study_identity']!=identity(study) or claim['input_sha256']!=expected_input_sha256:
                raise ValueError('FOREIGN_ROOT_CANNOT_SUPPLY_FAILURE_EVIDENCE')
            result=export_failure(study,folder,output,exc)
        except Exception:
            if diagnostics is not None:
                result=environment_failure(output,folder,exc,status='BOOTSTRAP_BLOCKED_NO_ROOT')
                print(json.dumps(result,indent=2),flush=True)
                try:files.download(result['review']['path'])
                except Exception:pass
                return result
            # Before authenticated source/diagnostics exist, never serialize an
            # arbitrary exception string (e.g. credentials in a mount error).
            result=dict(status='BOOTSTRAP_BLOCKED',reason=type(exc).__name__+': bootstrap failed before authenticated diagnostics were available',
                scientific_root_claimed=False,project_starts_this_invocation=0,infrastructure_reservations=0,
                optimizer_authorized=False,optimizer=dict(starts=0,scans=0,commits=0,movements=0))
            target=output/'v5_fix_result.zip'
            timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
            frames=[dict(file=Path(f.filename).name,line=f.lineno,function=f.name) for f in traceback.extract_tb(exc.__traceback__)[-20:]]
            diagnostic=dict(sequence=1,step='BOOTSTRAP_BEFORE_VERIFIED_DIAGNOSTICS',event='FINISHED',status='FAILED',
                start_utc=None,end_utc=timestamp,exception_type=type(exc).__name__,traceback_frames=frames,
                exception_message_withheld=True,scientific_root_claimed=False)
            with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
                z.writestr('REPORT.md','# V5 bootstrap blocked\n\n'+result['reason']+'\n\nNo scientific-root claim or capability/project reservation occurred.\n')
                z.writestr('AUDIT.json',json.dumps(result,indent=2))
                z.writestr('PROVISIONING_DIAGNOSTICS.jsonl',json.dumps(diagnostic)+'\n')
            result['review']=dict(path=str(target))
    print(json.dumps(result,indent=2),flush=True)
    try:files.download(result['review']['path'])
    except Exception as exc:print('Report saved at '+result['review']['path']+'; download unavailable: '+str(exc),flush=True)
    if result.get('blind_review'):
        try:files.download(result['blind_review']['path'])
        except Exception as exc:print('Blind bundle saved at '+result['blind_review']['path']+'; '+str(exc),flush=True)
    return result
