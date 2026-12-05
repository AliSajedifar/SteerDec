"""Frozen local-reference memberships and advice; NumPy only, never fitting.

Serialization and small-coverage decisions here are T9 engineering policy v1.
Provenance is a supplied claim, never certification of official Mo2oM fidelity.
"""
from dataclasses import dataclass
import hashlib
import io
import math
import os
from pathlib import Path, PurePosixPath
import tempfile

import numpy as np

from .pilot_journal import _decode
from .pilot_runtime import canonical_json, fingerprint

SCHEMA = 1
POLICY = 'local-reference-pair-cosine-07-03-v1'
WEIGHTS = {'semantic': 0.7, 'structural': 0.3}
EQUALITY_ATOL = 1e-12  # max-min <= this absolute tolerance; no relative tolerance


class ReferenceError(ValueError):
    pass


def _require(value, message):
    if not value:
        raise ReferenceError(message)


def _json(value):
    return _decode(canonical_json(value))


def _ids(value, label, *, empty=False):
    _require(type(value) in (tuple, list) and (empty or bool(value)), label+' must be explicit IDs')
    _require(all(type(x) is str and x.strip() for x in value), label+' has invalid IDs')
    _require(len(value) == len(set(value)), label+' has duplicate IDs')
    return tuple(value)


def numeric(value, *, dimensions=2):
    raw = np.asarray(value)
    _require(raw.dtype.kind in 'fiu' and raw.ndim == dimensions, 'Expected real numeric array of correct dimension')
    _require(np.isfinite(raw).all() and (raw >= 0).all(), 'Negative/nonfinite entry in raw numeric input')
    # Immutable bytes backing also prevents callers from re-enabling the write flag.
    return np.frombuffer(raw.tobytes(order='C'), dtype=raw.dtype).reshape(raw.shape)


def array_identity(array):
    return {'shape': list(array.shape), 'dtype': array.dtype.str,
            'sha256': hashlib.sha256(array.tobytes(order='C')).hexdigest()}


def internal_path(root, name):
    _require(type(name) is str and bool(name) and '\\' not in name and ':' not in name, 'Invalid bundle-relative path')
    p = PurePosixPath(name)
    _require(not p.is_absolute() and '..' not in p.parts and p.as_posix() == name and name != '.', 'Escaping/noncanonical path')
    root = Path(root).resolve()
    result = root/name
    _require(result.resolve().is_relative_to(root), 'Path escapes bundle through a link')
    return result


@dataclass(frozen=True, init=False)
class ReferenceArtifact:
    """Detached raw rows plus computed pairs. No P0, service map or candidate input."""
    metadata_json: str
    raw: tuple
    inputs: tuple
    pair_json: str

    def __init__(self, preparation_id, entity_ids, branches, *, source_status, provenance, source_inputs, input_arrays=None):
        _require(type(preparation_id) is str and bool(preparation_id.strip()), 'Missing preparation identity')
        ids = tuple(sorted(_ids(entity_ids, 'entity universe')))
        _require(source_status in ('synthetic_fixture', 'local_nocd_style', 'imported_claim'), 'Unsupported source-status label')
        provenance, source_inputs = _json(provenance), _json(source_inputs)
        _require(type(provenance) is dict and all(k in provenance for k in ('generator', 'settings', 'seeds', 'versions', 'costs')),
                 'Explicit generator/settings/seeds/versions/costs provenance required (unknown values may be null)')
        _require(type(provenance['generator']) is str and bool(provenance['generator'].strip()), 'Missing generator identifier')
        _require(type(source_inputs) is dict and bool(source_inputs), 'Persist frozen source inputs or immutable input references')
        _require(type(branches) is dict and set(branches) == set(WEIGHTS), 'Declare both branches, using null for absent branches')
        arrays, description, units = [], {}, {}
        for name in WEIGHTS:
            branch = branches[name]
            if branch is None:
                description[name] = {'status':'absent', 'row_ids':[], 'missing_ids':list(ids), 'zero_ids':[],
                                     'canonical_row_indices':[None]*len(ids), 'available_pair_count':0, 'array':None}
                units[name] = {}
                continue
            _require(type(branch) is dict and set(branch) == {'row_ids','values','missing_ids'}, 'Invalid raw branch schema')
            rows = _ids(branch['row_ids'], name+' rows', empty=True)
            missing = _ids(branch['missing_ids'], name+' missing rows', empty=True)
            _require(set(rows) <= set(ids) and set(missing) == set(ids)-set(rows), 'Unknown IDs or incorrect missing-row mapping')
            a = numeric(branch['values'])
            _require(a.shape[0] == len(rows) and a.shape[1] > 0, 'Wrong row count or empty community axis')
            arrays.append((name, a))
            u, zeros = {}, []
            for entity, row in zip(rows, a):
                scale = float(np.max(row))
                if scale == 0:
                    zeros.append(entity)
                    continue
                scaled = [float(x)/scale for x in row]
                norm = math.sqrt(math.fsum(x*x for x in scaled))
                u[entity] = tuple(x/norm for x in scaled)
            units[name] = u
            description[name] = {'status':'available' if len(u) == len(ids) else 'partial' if u else 'uninformative',
                'row_ids':list(rows), 'missing_ids':list(missing), 'zero_ids':zeros,
                'canonical_row_indices':[rows.index(e) if e in rows else None for e in ids],
                'available_pair_count':len(u)*(len(u)-1)//2, 'array':array_identity(a)}
        input_data = []
        for name, a in sorted((input_arrays or {}).items()):
            _require(type(name) is str and name.isidentifier(), 'Input array names must be identifiers')
            raw = np.asarray(a)
            input_data.append((name, numeric(raw, dimensions=raw.ndim)))
        pairs = []
        for i, a in enumerate(ids):
            for b in ids[i+1:]:
                active = [name for name in WEIGHTS if a in units[name] and b in units[name]]
                total = math.fsum(WEIGHTS[name] for name in active)
                contributions = {name:{'cosine':min(1.0, max(0.0, math.fsum(x*y for x,y in zip(units[name][a],units[name][b])))),
                                      'effective_weight':WEIGHTS[name]/total} for name in active}
                value = math.fsum(v['cosine']*v['effective_weight'] for v in contributions.values()) if active else None
                pairs.append({'entities':[a,b], 'association':value, 'branches':contributions})
        informative = []
        for entity in ids:
            values = [p['association'] for p in pairs if entity in p['entities'] and p['association'] is not None]
            if len(values) >= 2 and max(values)-min(values) > EQUALITY_ATOL:
                informative.append(entity)
        possible = len(pairs)
        coverage = sum(p['association'] is not None for p in pairs)
        partial = any(d['status'] != 'available' for d in description.values())
        metadata = {'schema_version':SCHEMA, 'transformation_policy':POLICY, 'preparation_id':preparation_id,
            'entity_ids':list(ids), 'entity_universe_id':fingerprint(list(ids)), 'source_status':source_status,
            'provenance':provenance, 'provenance_is_supplied_claim':True, 'official_mo2om_equivalence_verified':False,
            'source_inputs':source_inputs, 'source_inputs_sha256':fingerprint(source_inputs),
            'input_arrays':{name:array_identity(a) for name,a in input_data}, 'branches':description,
            'mixing':dict(WEIGHTS), 'numeric_policy':{'cosine':'float64 scaled rows and math.fsum', 'constant_row_atol':EQUALITY_ATOL,
                'constant_row_rtol':0, 'minimum_available_neighbors':2, 'top_k':3},
            'coverage':{'available_pairs':coverage, 'possible_pairs':possible, 'fraction':coverage/possible if possible else None},
            'informative_targets':informative, 'partial_availability':partial,
            'status':'uninformative' if not informative else 'partially_available' if partial else 'informative'}
        metadata['artifact_id'] = fingerprint(metadata)
        for pair in pairs:
            pair['evidence_id'] = 'refpair:'+metadata['artifact_id']+':'+fingerprint(pair['entities'])[:24]
        object.__setattr__(self, 'metadata_json', canonical_json(metadata))
        object.__setattr__(self, 'raw', tuple(arrays))
        object.__setattr__(self, 'inputs', tuple(input_data))
        object.__setattr__(self, 'pair_json', canonical_json(pairs))

    @property
    def metadata(self):
        return _decode(self.metadata_json)

    @property
    def artifact_id(self):
        return self.metadata['artifact_id']

    @property
    def pairs(self):
        return _decode(self.pair_json)

    @property
    def usable(self):
        return bool(self.metadata['informative_targets'])

    @property
    def known_ids(self):
        return frozenset(p['evidence_id'] for p in self.pairs if p['association'] is not None)

    def check_compatible(self, preparation_id, entity_ids):
        _require(self.metadata['preparation_id'] == preparation_id and self.metadata['entity_ids'] == sorted(entity_ids),
                 'Reference preparation/entity universe is incompatible')
        return self

    def advice(self, target):
        _require(target in self.metadata['entity_ids'], 'Unknown advice target')
        available = [p for p in self.pairs if target in p['entities'] and p['association'] is not None]
        useful = target in self.metadata['informative_targets']
        result = {'artifact_id':self.artifact_id, 'source_status':self.metadata['source_status'], 'policy':POLICY,
            'target':target, 'exposed':useful, 'reason':'ranked_associations' if useful else
            'insufficient_pair_coverage' if len(available)<2 else 'constant_association_row',
            'meaning':'Within-branch cosine association, mixed 0.7 semantic / 0.3 structural per available pair. Not a correctness probability or a required service placement. Divergence is permitted.',
            'related_entities':[]}
        if useful:
            available.sort(key=lambda p:(-p['association'], next(e for e in p['entities'] if e != target)))
            result['related_entities'] = [{'entity_id':next(e for e in p['entities'] if e != target),
                'association':p['association'], 'branches':p['branches'], 'evidence_id':p['evidence_id']} for p in available[:3]]
        return result

    def resolve(self, evidence_id):
        return next(({'artifact_id':self.artifact_id, **p} for p in self.pairs if p['evidence_id']==evidence_id), None)


def save_reference(reference, output_dir):
    _require(type(reference) is ReferenceArtifact, 'Expected frozen ReferenceArtifact')
    output = Path(output_dir).absolute()
    _require(not output.exists() and not output.name.startswith('.reference-staging-'), 'Choose a new finalized output directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.reference-staging-', dir=output.parent))
    from .pilot_paired import durable_bytes
    payloads = {'reference.json':reference.metadata_json.encode('utf-8')}
    for kind, values in (('raw',reference.raw), ('input',reference.inputs)):
        for name, array in values:
            stream = io.BytesIO()
            np.save(stream, array, allow_pickle=False)
            payloads[kind+'-'+name+'.npy'] = stream.getvalue()
    for name, data in payloads.items():
        durable_bytes(stage/name, data)
    manifest = {'schema_version':SCHEMA, 'complete':True, 'artifact_id':reference.artifact_id,
                'files':{n:hashlib.sha256(b).hexdigest() for n,b in payloads.items()}}
    durable_bytes(stage/'manifest.json', canonical_json(manifest).encode('utf-8'))
    _require(not output.exists(), 'Output appeared during save')
    os.rename(stage, output)
    return output


def load_reference(bundle, *, preparation_id=None, entity_ids=None):
    """Read once; verify content and derived metadata, detach from subsequent disk changes."""
    root = Path(bundle)
    try:
        _require(not root.name.startswith('.reference-staging-'), 'Staging directory is not a reference')
        manifest = _decode(internal_path(root, 'manifest.json').read_bytes())
        _require(type(manifest) is dict and set(manifest)=={'schema_version','complete','artifact_id','files'} and
                 type(manifest['schema_version']) is int and manifest['schema_version']==SCHEMA and manifest['complete'] is True,
                 'Unsupported/corrupt reference manifest')
        _require(type(manifest['files']) is dict and 'reference.json' in manifest['files'], 'Missing reference metadata')
        payloads = {}
        for name, digest in manifest['files'].items():
            data = internal_path(root, name).read_bytes()
            _require(hashlib.sha256(data).hexdigest()==digest, 'Corrupt hash: '+name)
            payloads[name] = data
        meta = _decode(payloads['reference.json'])
        _require(type(meta['schema_version']) is int and meta['schema_version']==SCHEMA and meta['transformation_policy']==POLICY,
                 'Unsupported reference schema/policy')
        branches = {}
        for name in WEIGHTS:
            d = meta['branches'][name]
            branches[name] = None if d['array'] is None else {'row_ids':d['row_ids'], 'missing_ids':d['missing_ids'],
                'values':np.load(io.BytesIO(payloads['raw-'+name+'.npy']), allow_pickle=False)}
        inputs = {name:np.load(io.BytesIO(payloads['input-'+name+'.npy']), allow_pickle=False) for name in meta['input_arrays']}
        expected = {'reference.json'} | {'raw-'+n+'.npy' for n,b in branches.items() if b is not None} | {'input-'+n+'.npy' for n in inputs}
        _require(set(payloads)==expected, 'Unexpected or missing reference files')
        result = ReferenceArtifact(meta['preparation_id'], meta['entity_ids'], branches, source_status=meta['source_status'],
            provenance=meta['provenance'], source_inputs=meta['source_inputs'], input_arrays=inputs)
        _require(result.metadata_json==canonical_json(meta) and result.artifact_id==manifest['artifact_id'], 'Reference identity/derived metadata mismatch')
        if preparation_id is not None or entity_ids is not None:
            result.check_compatible(preparation_id, entity_ids or ())
        return result
    except (OSError, ValueError, TypeError, KeyError, EOFError) as exc:
        raise ReferenceError('Invalid/incompatible reference: '+str(exc)) from exc


def from_prepared(prepared, branches, provenance, *, source_status='imported_claim', extra_inputs=None):
    from .pilot_pipeline import validated_snapshot
    snapshot = validated_snapshot(prepared)
    return ReferenceArtifact(snapshot.preparation_id, snapshot.entity_ids, branches, source_status=source_status,
        provenance=provenance, source_inputs={'preparation_metadata':snapshot.metadata,
            'freshness':'compatible frozen evidence; live inventory only checked when caller supplies project_root to load_bundle'},
        input_arrays={'vectors':snapshot.vectors, 'idf':snapshot.idf, **(extra_inputs or {})})


def import_reference(prepared, specification, output_dir):
    """Import JSON provenance + explicit raw row maps and relative .npy files."""
    path = Path(specification)
    try:
        spec_bytes = path.read_bytes()
        spec = _decode(spec_bytes)
        _require(set(spec)=={'schema_version','preparation_id','source_status','provenance','branches'} and
                 type(spec['schema_version']) is int and spec['schema_version']==SCHEMA, 'Invalid import schema')
        _require(spec['preparation_id']==prepared.preparation_id, 'Import preparation mismatch')
        _require(set(spec['branches'])==set(WEIGHTS), 'Declare both input branches')
        branches, input_hashes = {}, {}
        for name,b in spec['branches'].items():
            if b is None:
                branches[name] = None
                continue
            _require(set(b)=={'file','row_ids','missing_ids'}, 'Invalid import branch schema')
            _require(type(b['file']) is str and b['file'].endswith('.npy'), 'Raw import files must be numeric NPY')
            data = internal_path(path.parent,b['file']).read_bytes()
            input_hashes[name] = {'file':b['file'],'sha256':hashlib.sha256(data).hexdigest()}
            branches[name] = {'row_ids':b['row_ids'], 'missing_ids':b['missing_ids'],
                'values':np.load(io.BytesIO(data), allow_pickle=False)}
        provenance = {**spec['provenance'], 'supplied_import_specification':spec,
                      'import_specification_sha256':hashlib.sha256(spec_bytes).hexdigest(),
                      'import_raw_files':input_hashes}
        result = from_prepared(prepared, branches, provenance, source_status=spec['source_status'])
        save_reference(result, output_dir)
        return result
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ReferenceError('Reference import failed: '+str(exc)) from exc
