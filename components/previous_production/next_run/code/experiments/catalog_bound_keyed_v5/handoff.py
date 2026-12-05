"""Pure initial references and validated future P0 export without live authority."""
from copy import deepcopy
from pathlib import Path
from time import perf_counter
from .contract import raw,decode,identity,require,PilotConfig,PilotState,state_dict
from experiments.service_count.projects import initialize
from experiments.count_first.handoff import rebind
from experiments.boundary_planner.ledger import exact

ROLE_ORDER=('MODEL','FQN_S6','FQN_A_S')

def initial_catalog(study,prepared,initializers,catalogs):
    result={}
    for name in study['project_order']:
        plan=study['projects'][name];base=prepared[name]['snapshot']['input']['original'];rows={}
        def start(count,assignments=None):
            cfg=deepcopy(base['context']['configuration']);cfg.update(service_ids=['service_'+str(i+1) for i in range(count)],num_services=count)
            config=PilotConfig.from_dict(cfg)
            state=PilotState.from_candidate(plan['preparation_id'],assignments,config) if assignments is not None else initialize(config,plan['preparation_id'],plan['occupancy']['min'],plan['occupancy']['max'])[0]
            return dict(status='VALID_START',service_count=count,configuration=config.to_dict(),state=state_dict(state))
        initial=initializers.get(name)
        if initial:
            require(initial['status']=='VALID_INITIALIZER','ACCEPTED_FINAL_ONLY')
            rows['MODEL']=start(initial['service_count'],initial['state']['assignments'])
        for role,count in [('FQN_S6',6)]+([('FQN_A_S',catalogs[name]['service_count'])] if catalogs.get(name) else []):
            try:
                rows[role]=start(count)
                if count==6:
                    require(rows[role]['state']['assignments']==base['parent']['assignments'],'ORIGINAL_FQN_S6_P0_MATCH')
                    rows[role]['registered_baseline_verified']=True
            except Exception as exc:
                if 'ORIGINAL_FQN_S6_P0_MATCH' in str(exc):raise
                rows[role]=dict(status='REFERENCE_UNAVAILABLE',service_count=count,reason=type(exc).__name__+': '+str(exc))
        result[name]=dict(role_order=[r for r in ROLE_ORDER if r in rows],roles=rows)
    return result

def rebound_key(prepared,count,state):
    return identity(dict(source=identity(prepared),service_count=count,state=state))

def rebound_once(prepared,count,state,root):
    key=rebound_key(prepared,count,state);directory=Path(root)/'rebound-inputs';directory.mkdir(exist_ok=True)
    target=directory/(key+'.json');reserved=directory/(key+'.reserved.json')
    if target.exists():return decode(target.read_bytes())
    require(not reserved.exists(),'REBOUND_INTERRUPTED_CHARGED')
    require(len(list(directory.glob('*.reserved.json')))<12,'REBOUND_STATE_CAP')
    exact(reserved,raw(dict(state_id=state['state_id'],service_count=count,source_identity=identity(prepared),charge=1)))
    tick=perf_counter();data=rebind(prepared,count,state['assignments'])
    value=dict(prepared=data,seconds=perf_counter()-tick,scope='Post-seal compatibility construction including required parent Q; one shared state/view observation, not an optimizer scan')
    exact(target,raw(value));return value

def export_p0(study,prepared,initializers,source_identity,root):
    result={}
    for name in study['project_order']:
        initializer=initializers.get(name)
        if not initializer:
            result[name]=dict(status='UNAVAILABLE_INVALID_OR_UNDELIVERED',optimizer_authorized=False);continue
        require(initializer['status']=='VALID_INITIALIZER','ACCEPTED_FINAL_ONLY')
        count=initializer['service_count'];key=rebound_key(prepared[name],count,initializer['state']);target=Path(root)/'rebound-inputs'/(key+'.json')
        if not target.exists():
            result[name]=dict(status='UNAVAILABLE_REBOUND_INTERRUPTED',optimizer_authorized=False);continue
        data=decode(target.read_bytes())['prepared']
        require(data['snapshot']['input']['original']['parent']==initializer['state'],'EXACT_EXPORTED_P0')
        result[name]=dict(status='VALIDATED_FUTURE_P0',optimizer_authorized=False,requires_separate_authorization=True,
            project=name,service_count=count,future_focus_k=6,initializer_identity=identity(initializer),
            prepared_identity=identity(data),prepared=data,source_identity=source_identity,
            model_profile=study['projects'][name]['model_profile'],runtime_profile=study['projects'][name]['runtime_profile'],
            compatibility_notice='Embedded original snapshot future allowance is inactive compatibility metadata. This export grants zero live optimizer allowance.',
            limits=dict(optimizer_starts=0,scans=0,commits=0,movements=0))
    return dict(schema='single-map-patch-future-P0-v1',optimizer_authorized=False,project_order=study['project_order'],projects=result)
