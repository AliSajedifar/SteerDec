"""Small immutable manifest, arm matrix and compatible R2 scheduling adapter."""
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from steerdec.lexical_ablation_spec import read, safe_id
from steerdec.lexical_ablation_model import ModelProfile
from steerdec.v3_turbomq import canonical_json, fingerprint
from steerdec.v3_journal import _decode
from steerdec.weighted_pair_export import sha
from steerdec.weighted_representation import require
from steerdec.weighted_episode_protocol import load_input
from steerdec.focus_spec import FocusSpec, INPUT_SCHEMA, STUDY as CONTRACT_STUDY, QUALIFIED_VALUES
from steerdec.frozen_six import SixProjectSchedule
from . import STUDY, ARM_SCHEMA, ALGORITHM, SOURCE, DEFAULT_LIMITS, NOT_AUTHORIZED
from .projects import PreparedProject, load_prepared
from .model import seeded, qualification, runtime_profile

ROOT = Path(__file__).resolve().parents[2]
SPEC_SCHEMA = 'steerdec-fixed-focus-study-spec-v1'
PLAN_SCHEMA = 'steerdec-fixed-focus-plan-v2'

def code_binding():
    files = {p.relative_to(ROOT).as_posix():sha(p.read_bytes())
             for folder in ('steerdec','experiments') for p in sorted((ROOT/folder).rglob('*'))
             if p.is_file() and p.suffix in ('.py','.txt','.json')}
    return dict(files=files,identity=fingerprint(files))

def reference(base, ref):
    require(set(ref) in ({'path'},{'path','sha256'}), 'REFERENCE_FIELDS')
    path = (Path(base)/ref['path']).resolve()
    raw = path.read_bytes()
    require('sha256' not in ref or sha(raw) == ref['sha256'], 'REFERENCE_BYTES:'+str(path))
    ref['sha256']=sha(raw) # Draft path references are sealed automatically; supplied hashes must match.
    return _decode(raw)

@dataclass(frozen=True)
class StudySpec:
    _json: str
    @classmethod
    def from_dict(cls, v):
        require(set(v) == {'schema','study_id','projects','focus_k_values','pairs','blocks','arm_order',
                'limits','protocol_seal','baseline_k','output_root','policy_scope','execution'}, 'STUDY_SPEC_FIELDS')
        require(v['schema'] == SPEC_SCHEMA and v['execution'] == NOT_AUTHORIZED, 'DRY_STUDY_SPEC_REQUIRED')
        safe_id(v['study_id'])
        require(v['policy_scope'] == 'independent-cold-fixed-focus; no cross-arm scientific reuse; no promotion', 'POLICY_SCOPE')
        require(v['projects'] and v['blocks'] and v['pairs'] and v['focus_k_values'], 'EMPTY_ARM_MATRIX')
        require(len({safe_id(p['id']) for p in v['projects']}) == len(v['projects']), 'DUPLICATE_PROJECT')
        require(len({safe_id(b['id']) for b in v['blocks']}) == len(v['blocks']), 'DUPLICATE_BLOCK')
        require(all(set(p)=={'seed','replicate'} and type(p['seed']) is int and 0 <= p['seed'] < 2**31-2 and type(p['replicate']) is int and
                    p['replicate'] >= 0 for p in v['pairs']), 'PAIRED_SEED_REPLICATE')
        require(len({(p['seed'],p['replicate']) for p in v['pairs']}) == len(v['pairs']), 'DUPLICATE_PAIR')
        require(all(type(k) is int and k >= 3 for k in v['focus_k_values']) and
                len(set(v['focus_k_values'])) == len(v['focus_k_values']) and type(v['baseline_k']) is int, 'FOCUS_VALUES')
        # Movement semantics are part of the exact R2 contract, not an arbitrary knob.
        # Other budgets may be represented by a future separately qualified adapter.
        require(v['limits'] == DEFAULT_LIMITS and v['protocol_seal'] is None,
                'NONDEFAULT_PROTOCOL_REQUIRES_SEPARATELY_SEALED_SUPPORTED_ADAPTER')
        return cls(canonical_json(v))
    @property
    def value(self): return _decode(self._json)

def prepare(spec, base):
    s = StudySpec.from_dict(spec).value
    projects = {}
    for entry in s['projects']:
        require(set(entry)=={'id','prepared','original_P0_id','metric_view_id','formula_profile'}, 'PROJECT_ENTRY_FIELDS')
        p = load_prepared(reference(base,entry['prepared']),project=entry['id'])
        d = p.value
        require(d['id']==entry['id'] and d['original_P0_id']==entry['original_P0_id'] and
                d['metric_view']['evaluation_view_id']==entry['metric_view_id'] and
                d['metric_view']['formula_profile']==entry['formula_profile'], 'PROJECT_ENTRY_BINDING')
        projects[entry['id']] = d
    blocks = {}
    for block in s['blocks']:
        require(set(block)=={'id','model_profile','runtime_profile','algorithm','source_semantics'}, 'BLOCK_FIELDS')
        require(block['algorithm']==ALGORITHM and block['source_semantics']==SOURCE, 'UNSUPPORTED_ALGORITHM_OR_SOURCE_ADAPTER')
        model = ModelProfile.from_dict(reference(base,block['model_profile']))
        runtime = reference(base,block['runtime_profile'])
        blocks[block['id']] = dict(model_profile=model.value,runtime_profile=runtime,
            technical_qualification=qualification(model),algorithm=block['algorithm'],source_semantics=block['source_semantics'])
    arms = matrix(s,projects,blocks)
    plan=dict(schema=PLAN_SCHEMA,study=STUDY,spec=s,projects=projects,blocks=blocks,arms=arms,
        source_binding=code_binding(),execution=NOT_AUTHORIZED,totals=totals(s,arms))
    return {**plan,'run_id':fingerprint(plan)}

def matrix(s, projects, blocks):
    require(set(projects)=={e['id'] for e in s['projects']} and set(blocks)=={b['id'] for b in s['blocks']}, 'RESOLVED_ROSTER')
    for entry in s['projects']:
        d=projects[entry['id']]
        require(d['id']==entry['id'] and d['original_P0_id']==entry['original_P0_id'] and
                d['metric_view']['evaluation_view_id']==entry['metric_view_id'] and
                d['metric_view']['formula_profile']==entry['formula_profile'], 'RESOLVED_PROJECT_BINDING')
    for entry in s['blocks']:
        block=blocks[entry['id']]
        require(block['algorithm']==entry['algorithm']==ALGORITHM and block['source_semantics']==entry['source_semantics']==SOURCE and
            block['technical_qualification']==qualification(ModelProfile.from_dict(block['model_profile'])), 'RESOLVED_BLOCK_BINDING')
    arms=[]
    for name,bid,pair,k in product([e['id'] for e in s['projects']],[b['id'] for b in s['blocks']],s['pairs'],s['focus_k_values']):
        p=PreparedProject.from_dict(projects[name]); fs=p.focus(k)
        model=seeded(ModelProfile.from_dict(blocks[bid]['model_profile']),pair['seed'])
        key=dict(project=name,block=bid,focus_k=k,**pair)
        arm_id=safe_id(f"{name}.{bid}.k{k}.seed{pair['seed']}.rep{pair['replicate']}")
        arms.append(dict(id=arm_id,**key,**p.dimensions(),focus_spec=fs.to_dict(),
            project_identity=p.identity,model_profile_identity=model.identity,
            dispatch_qualification='QUALIFIED_TECHNICAL_FACTORS_ONLY' if k in QUALIFIED_VALUES and
                qualification(model)!='UNQUALIFIED' and blocks[bid]['runtime_profile']==runtime_profile() else 'UNQUALIFIED'))
    if s['arm_order'] != 'project-block-pair-k':
        require(type(s['arm_order']) is list and len(s['arm_order'])==len(arms) and
                set(s['arm_order'])=={a['id'] for a in arms}, 'COMPLETE_EXPLICIT_ARM_ORDER_REQUIRED')
        by_id={a['id']:a for a in arms};arms=[by_id[i] for i in s['arm_order']]
    require(len({a['id'].casefold() for a in arms})==len(arms),'ARM_NAMESPACE_COLLISION')
    return arms

def totals(s,arms):
    n=len(arms);lim=s['limits']
    return dict(arms=n,model_starts=n*lim['max_model_starts'],focus_scans=n*lim['max_focus_scan_entries'],
        rounds=n*lim['max_rounds'],component_movements=n*lim['max_component_movements'],
        maximum_raw_rows=sum(a['focus_spec']['effective_row_allowance']*lim['max_focus_scan_entries'] for a in arms))

def validate_plan(plan, *, actual_source=True):
    require(plan.get('schema')==PLAN_SCHEMA and plan['study']==STUDY and plan['execution']==NOT_AUTHORIZED and
            fingerprint({k:v for k,v in plan.items() if k!='run_id'})==plan['run_id'], 'PLAN_IDENTITY')
    StudySpec.from_dict(plan['spec'])
    if actual_source: require(plan['source_binding']==code_binding(), 'ACTUAL_SOURCE_BINDING_CHANGED')
    expected=matrix(plan['spec'],plan['projects'],plan['blocks'])
    require(expected==plan['arms'] and totals(plan['spec'],expected)==plan['totals'],'PLAN_ARM_MATRIX_OR_TOTALS')
    return plan

def arm_bundle(plan, arm):
    require(arm in plan['arms'],'UNPLANNED_ARM')
    d=deepcopy(plan['projects'][arm['project']]); name=d['id']; s=d['snapshot'];block=plan['blocks'][arm['block']]
    profile=seeded(ModelProfile.from_dict(block['model_profile']),arm['seed'])
    original=s['input']; s['input']={**original,'schema':INPUT_SCHEMA,'focus_spec':arm['focus_spec']}
    c,p0=load_input(s['input'])
    s['start']['original_arm_binding']=dict(P0_state_id=p0.state_id,contract_hash=c.contract_hash,
        input_hash=fingerprint(s['input']),preparation_id=p0.preparation_id,weighted_context_id=c.graph.context_id)
    s['start']['fresh_campaign']=CONTRACT_STUDY
    settings=dict(schema=ARM_SCHEMA,campaign_id=STUDY+'.'+plan['run_id']+'.'+arm['id'],arm=arm,
        project_order=[name],live_projects=[name],limits=plan['spec']['limits'],model_profile=profile.value,
        algorithm=block['algorithm'],source_semantics=block['source_semantics'])
    binding=dict(study=STUDY,campaign=settings['campaign_id'],run_id=plan['run_id'],arm=arm,
        settings_sha256=fingerprint(settings),snapshot_sha256=fingerprint(s),project_identity=arm['project_identity'],
        focus_spec=arm['focus_spec'],limits=settings['limits'],algorithm=block['algorithm'],
        source_semantics=block['source_semantics'],model_profile_identity=profile.identity,
        runtime_profile_identity=fingerprint(block['runtime_profile']),source_identity=plan['source_binding']['identity'])
    return dict(settings=settings,binding=binding,snapshots={name:s},tables={},table_provenance={},
        predecessor_evidence={},source_binding=plan['source_binding'],roster=dict(projects=[]),
        metric_views={name:d['metric_view']},report_inputs={n:bytes.fromhex(b) for n,b in d['lexical_inputs_hex'].items()},native_capability=None)

class ManifestSchedule(SixProjectSchedule):
    @property
    def total_commits(self): return self.commits
    def order(self, registered): return list(registered)
    def starts(self, project): return self.total_starts
    def limits(self, project): return {**super().limits(project),'total_commits':self.total_commits}

def binding_schedule(b):
    require(b['study']==STUDY and b['algorithm']==ALGORITHM and b['source_semantics']==SOURCE and
            b['limits']==DEFAULT_LIMITS and b['campaign']==STUDY+'.'+b['run_id']+'.'+b['arm']['id'], 'MANIFEST_SCHEDULE_BINDING')
    fs=FocusSpec.from_dict(b['focus_spec']);require(fs.focus_k==b['arm']['focus_k'],'MANIFEST_FOCUS_BINDING')
    l=b['limits'];return ManifestSchedule(b['campaign'],True,l['max_model_starts'],l['max_rounds'],l['max_rounds'])

def arm_schedule(bundle):
    s=bundle['settings'];b=bundle['binding'];name=b['arm']['project']
    require(s['schema']==ARM_SCHEMA and fingerprint(s)==b['settings_sha256'] and
            fingerprint(bundle['snapshots'][name])==b['snapshot_sha256'] and
            s['arm']==b['arm'] and s['project_order']==s['live_projects']==list(bundle['snapshots'])==[name] and
            ModelProfile.from_dict(s['model_profile']).identity==b['model_profile_identity'], 'MANIFEST_BUNDLE_BINDING')
    return binding_schedule(b)
