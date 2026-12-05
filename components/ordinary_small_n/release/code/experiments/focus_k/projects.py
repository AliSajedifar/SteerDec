"""Normalized prepared inputs and a strict adapter for the archived R2 bank."""
from copy import deepcopy
from dataclasses import dataclass
from steerdec.focus_k_study import EndpointBank
from steerdec.focus_spec import FocusSpec, INPUT_SCHEMA
from steerdec.lexical_ablation_spec import safe_id
from steerdec.weighted_episode_protocol import load_input
from steerdec.frozen_six_report import view_for
from steerdec.v3_turbomq import canonical_json, fingerprint
from steerdec.v3_journal import _decode
from steerdec.weighted_representation import require

SCHEMA = 'steerdec-prepared-focus-project-v1'

@dataclass(frozen=True)
class PreparedProject:
    _json: str

    @classmethod
    def from_dict(cls, value):
        require(set(value) == {'schema','id','source_identity','snapshot','original_P0_id',
                'metric_view','lexical_inputs_hex','lexical_provenance'}, 'PREPARED_PROJECT_FIELDS')
        require(value['schema'] == SCHEMA, 'UNSUPPORTED_PREPARED_PROJECT_SCHEMA')
        name = safe_id(value['id']); s = value['snapshot']
        require(s['project'] == name and not s['own_records'] and
                s['start']['inherited_movements'] == s['start']['inherited_recorded_attempts'] == 0,
                'PREPARED_PROJECT_MUST_BE_COLD')
        c, p0 = load_input(s['input'])
        require(set(s['assignments']) == {value['original_P0_id']} == {p0.state_id} and
                s['assignments'][p0.state_id] == s['input']['original']['parent'], 'ORIGINAL_P0_BINDING')
        from steerdec.vgr_import import _restore_graph
        _restore_graph(s,{})
        view = view_for(value['metric_view'])
        require(view.preparation_id == p0.preparation_id and view.config.to_dict() == c.graph.config.to_dict(),
                'DIRECTED_METRIC_VIEW_PREPARATION_BINDING')
        require(value['source_identity'] and value['lexical_provenance'], 'PREPARATION_PROVENANCE_REQUIRED')
        for member, body in value['lexical_inputs_hex'].items():
            require(member.startswith('evaluation/'+name+'/') and '..' not in member.split('/'), 'LEXICAL_MEMBER_PATH')
            bytes.fromhex(body)
        return cls(canonical_json(value))

    @property
    def value(self): return _decode(self._json)
    @property
    def identity(self): return fingerprint(self.value)
    def focus(self, k):
        c, _ = load_input(self.value['snapshot']['input'])
        return FocusSpec.create(focus_k=k, service_count=len(c.graph.config.service_ids),
                component_count=len(c.graph.config.components), inherited_row_allowance=c.base.scan_limit)
    def dimensions(self):
        c, _ = load_input(self.value['snapshot']['input'])
        return dict(entity_count=len(c.graph.config.entity_ids),component_count=len(c.graph.config.components),
                    service_count=len(c.graph.config.service_ids))

def from_r2_bank(value, project):
    """The original reader still enforces its original six-project schema/guards."""
    bank = EndpointBank.from_dict(value)
    data = bank.value
    require(project in data['snapshots'], 'PROJECT_NOT_IN_AUTHENTICATED_R2_BANK')
    snapshot=deepcopy(data['snapshots'][project]);c,p0=load_input(snapshot['input'])
    old=deepcopy(snapshot['start']['original_arm_binding'])
    current=dict(P0_state_id=p0.state_id,contract_hash=c.contract_hash,input_hash=fingerprint(snapshot['input']),
                 preparation_id=p0.preparation_id,weighted_context_id=c.graph.context_id)
    require({k:v for k,v in old.items() if k!='contract_hash'}=={k:v for k,v in current.items() if k!='contract_hash'},
            'R2_ARCHIVE_NUMERICAL_INPUT_IDENTITY')
    # The bank retains the original pre-FocusSpec source-bound contract. Only
    # the explicit successor binding changes; input, P0 and old evidence do not.
    snapshot['start']['original_arm_binding']=current
    return PreparedProject.from_dict(dict(schema=SCHEMA,id=project,source_identity=dict(
        adapter='archived-r2-cold-bank-v1',bank_identity=bank.identity,
        original_snapshot_identity=fingerprint(data['snapshots'][project]),
        binding_translation=dict(path='/snapshot/start/original_arm_binding/contract_hash',before=old['contract_hash'],after=current['contract_hash'])),snapshot=snapshot,
        original_P0_id=data['original_P0_ids'][project],metric_view=data['metric_views'][project],
        lexical_inputs_hex={n:b for n,b in data['report_inputs_hex'].items() if n.startswith('evaluation/'+project+'/')},
        lexical_provenance=dict(adapter='unchanged-r2-bank-members',bank_identity=bank.identity)))

def load_prepared(value, *, project=None):
    if value.get('schema') == SCHEMA: return PreparedProject.from_dict(value)
    if value.get('schema') == 'steerdec-cold-r2-endpoint-bank-v1':
        require(project is not None, 'R2_BANK_PROJECT_REQUIRED')
        return from_r2_bank(value,project)
    raise ValueError('UNSUPPORTED_PROJECT_ARCHIVE_SCHEMA: expected normalized prepared-focus-project-v1 or cold-r2-endpoint-bank-v1; no parser fallback')
