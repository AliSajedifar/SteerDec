"""Safe, manifest-bound private diagnostic inputs. No model or commit actions."""
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

from .v3_journal import _decode, implementation_record
from .v3_contract import V3Contract, context_from_record
from .pilot_journal import state_from_dict
from .v3_focus_public import RANDOM_SEEDS, make_public
from .v3_shadow import FocusRequest

VERSION='steerdec-v3-focus-input-bundle-v1'
CONTEXTS=('Plants/P0','Plants/P1','FlowChat/P0','FlowChat/P1')


def file_hash(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()


def unpack_bundle(archive,destination):
    """Validate all members before writing; no guessed inner directory or unsafe paths."""
    destination=Path(destination)
    if destination.exists(): raise FileExistsError('Fresh input directory required')
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(names)!=len(set(names)) or len(names)>1000 or sum(i.file_size for i in infos)>512*1024**2:
            raise ValueError('Duplicate names or oversized input bundle')
        for info in infos:
            p=PurePosixPath(info.filename)
            if (p.is_absolute() or '..' in p.parts or any(':' in s or '\\' in s for s in p.parts)
                    or info.is_dir() or (info.external_attr>>16)&0o170000==0o120000):
                raise ValueError('Unsafe input bundle member')
        manifest=_decode(z.read('MANIFEST.json'))
        if set(manifest)!= {'schema','files'} or manifest['schema']!=VERSION: raise ValueError('Unknown bundle')
        if set(names)!=set(manifest['files'])|{'MANIFEST.json'}: raise ValueError('Manifest member mismatch')
        for name,info in manifest['files'].items():
            data=z.read(name)
            if len(data)!=info['bytes'] or hashlib.sha256(data).hexdigest()!=info['sha256']:
                raise ValueError('Input checksum mismatch: '+name)
        destination.mkdir(parents=True)
        for name in names:
            target=destination/name; target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(z.read(name))
    return verify_bundle(destination)


def verify_bundle(root):
    root=Path(root); manifest=_decode((root/'MANIFEST.json').read_bytes())
    if manifest['schema']!=VERSION: raise ValueError('Unknown bundle')
    for name,info in manifest['files'].items():
        p=(root/name).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file(): raise ValueError('Missing/unsafe bundle input')
        if p.stat().st_size!=info['bytes'] or file_hash(p)!=info['sha256']: raise ValueError('Bundle input changed')
    schedule=_decode((root/'bundle.json').read_bytes())
    if tuple(c['name'] for c in schedule['contexts'])!=CONTEXTS or tuple(schedule['random_seeds'])!=RANDOM_SEEDS:
        raise ValueError('Four-context/seed schedule changed')
    return schedule


def load_context(root,entry):
    # Deliberately does not read the reference file. Prompt building gets only public.
    value=_decode((Path(root)/entry['input']).read_bytes())
    context=context_from_record(value['context'])
    contract=V3Contract.from_dict(context,value['contract'])
    if implementation_record(contract)!=value['source_implementation']: raise ValueError('D source compatibility mismatch')
    parent=state_from_dict(value['parent'],context.config,context.preparation_id)
    if not contract.exact or len(context.config.service_ids)!=6 or contract.edit_budget!=15:
        raise ValueError('Frozen D/fixed-K/budget mismatch')
    public=make_public(FocusRequest.from_context(context,parent,focus_count=6),
        minimum=contract.guard_min_service_size,maximum=contract.guard_max_service_size,
        edits_used=value['edits_used'],edit_budget=contract.edit_budget,source_cards=value['source_cards'])
    return contract,parent,public,value


def load_reference(root,entry):
    with gzip.open(Path(root)/entry['reference'],'rb') as f: return _decode(f.read())
