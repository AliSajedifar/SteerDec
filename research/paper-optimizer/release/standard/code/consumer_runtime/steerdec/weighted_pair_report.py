"""Closed-state structural report. Diagnostics are attached later by a separate script."""
from fractions import Fraction

from .v3_turbomq import canonical_json, fingerprint, verify_endpoint
from .pilot_journal import state_from_dict
from .pilot_proposals import state_dict
from .weighted_representation import verify_weighted_endpoint, require
from .weighted_episode_protocol import VERSION, PROJECTS, DECLARATION, load_input


def table_facts(table):
    if table is None:return {'domain_size':None,'generated':0,'assessed':0,'hard_valid':0,'admissible':0,'complete':None,'full_table_hash':None,'selected':None}
    return {'domain_size':table['domain_size'],'generated':table['domain_size'],'assessed':len(table['candidates']),
        'hard_valid':sum(r['hard_valid'] is True for r in table['candidates']),
        'admissible':sum(r['admissible'] for r in table['candidates']),'complete':table['complete'],
        'full_table_hash':table['candidate_table_hash'],'selected':table['selected']}


def project_graph(value):
    c,_=load_input(value)
    return {'weighted_context_id':c.graph.context_id,'contract_hash':c.contract_hash,
        'weighted_manifest_hash':fingerprint(value['weighted_graph']),'configuration':c.graph.config.to_dict(),
        'weighted_edges':c.graph.weighted_edges,'contract':c.to_dict(),
        'initializer':value['original'].get('source_provenance',{}),
        'source_cards_and_site_provenance':'exact immutable input; full graph site lists omitted here'}


def build_report(bundle, state, *, failure=None):
    if state is not None:require(state['closed'] is not None,'metrics_wait_for_scientific_closure')
    charged=[a for a in state['attempts'] if a['starts']] if state else []
    origins=[a.get('completion',{}).get('proposal_origin') for a in charged]
    scientific_status=('NOT_STARTED' if not charged else 'MOCK_ONLY' if all(o=='mock_transport' for o in origins)
        else 'LIVE_DEVELOPMENT' if all(o=='live_ollama' for o in origins) else 'INCOMPLETE_PROVIDER_ORIGIN')
    report={'protocol':VERSION,'declaration':DECLARATION,'binding':bundle['binding'],
        'status':state['closed'] if state else 'NOT_STARTED_OR_UNVERIFIABLE',
        'failure':failure,'scientific_status':scientific_status,
        'generation_starts':state['generation_starts'] if state else 0,
        'journal_hash':state['journal_hash'] if state else None,'projects':{},'rounds':[],'endpoints':[],
        'primary_measurement':'last confirmed exact Q_w_LLM minus Q_w_GRAPH at common P0 and ceilings',
        'claim':DECLARATION['claim'],'diagnostics_status':'NOT_YET_ATTACHED'}
    for name in PROJECTS:
        c,p0=load_input(bundle['model_inputs'][name]);control=bundle['controls'][name]
        p={'states':{},'arms':{},'graph':project_graph(bundle['model_inputs'][name])}
        p['initializer']={'kind':'DETERMINISTIC_FQN_P0' if name in ('FlowChat','AcmeAir') else 'ORIGINAL_FROZEN_PLANTS_P0',
                          'new_P0_generation':False,'original_input_binding':bundle['binding']}
        def keep(s):
            p['states'][s.state_id]={'state':state_dict(s),'Q_w':str(verify_weighted_endpoint(c.graph,s)),
                                    'Q_old':str(verify_endpoint(c.base.context,s))}
        keep(p0);p['P0']=p0.state_id
        sources={'WEIGHTED_GRAPH':control['states']}
        if state:sources['WEIGHTED_LLM']=[{'state':state_dict(s),'revision':i} for i,s in enumerate(state['projects'][name]['states'])]
        else:sources['WEIGHTED_LLM']=[{'state':state_dict(p0),'revision':0}]
        for arm,states in sources.items():
            ids=[]
            for entry in states:
                s=state_from_dict(entry['state'],c.graph.config,c.graph.preparation_id);keep(s);ids.append(s.state_id)
            p['arms'][arm]={'state_ids':ids,'final_state_id':ids[-1],
                'origin':'verified_precomputed_control' if arm=='WEIGHTED_GRAPH' else report['scientific_status'],
                'confirmed_endpoint_verified':arm=='WEIGHTED_GRAPH' or state is not None}
            actual=control['attempts'] if arm=='WEIGHTED_GRAPH' else state['projects'][name]['attempts'] if state else []
            current=p0;component_cost=0;entity_cost=0
            for number in range(1,4):
                a=actual[number-1] if number<=len(actual) else None
                table=a.get('table') if a else None
                outcome=(a['outcome'] or 'interrupted_unconfirmed') if a else 'not_scheduled_after_close'
                cached=None
                if a and a.get('cache_of_slot'):
                    cached=next(v for v in state['attempts'] if v['reservation']['slot']==a['cache_of_slot'])['table']
                selected=table['selected'] if table else None
                committed=bool(a and outcome=='committed')
                before=current;gain=Fraction(0);receipt=None
                if committed:
                    child=a['child'] if arm=='WEIGHTED_LLM' else state_from_dict(a['child'],c.graph.config,c.graph.preparation_id)
                    current=child;gain=verify_weighted_endpoint(c.graph,current)-verify_weighted_endpoint(c.graph,before)
                    component_cost+=selected['moved_components'];entity_cost+=selected['moved_entities']
                    receipt=a['endpoint'] if arm=='WEIGHTED_LLM' else a['commit']
                row={'project':name,'arm':arm,'attempt':number,'outcome':outcome,'actual_attempt':a is not None,
                    'parent_state_id':before.state_id,'confirmed_state_id':current.state_id,
                    'focus':(a.get('focus') if arm=='WEIGHTED_LLM' else table['focus']) if a else None,
                    'parent_Q_w':str(verify_weighted_endpoint(c.graph,before)),
                    'confirmed_Q_w':str(verify_weighted_endpoint(c.graph,current)),'committed_exact_gain':str(gain),
                    'committed_operation':selected['operation'] if committed else None,
                    'moved_components':selected['moved_components'] if committed else 0,
                    'moved_entities':selected['moved_entities'] if committed else 0,
                    'cumulative_component_movements':component_cost,'cumulative_entity_movements':entity_cost,
                    'commit_receipt':receipt,'commit_event':a.get('commit_receipt') if a and arm=='WEIGHTED_LLM' else None,
                    'generation_starts':a['starts'] if a and arm=='WEIGHTED_LLM' else 0,
                    'usage':a.get('completion',{}).get('usage') if a and arm=='WEIGHTED_LLM' else None,
                    'provider_integrity':a.get('completion',{}).get('input_integrity_status') if a and arm=='WEIGHTED_LLM' else None,
                    'scan_seconds':a.get('scan_receipt',{}).get('seconds') if a and arm=='WEIGHTED_LLM' else None,
                    'generation_transport_seconds':a.get('completion',{}).get('elapsed_generation_transport_seconds') if a and arm=='WEIGHTED_LLM' else None,
                    'graph_original_attempt_seconds':a.get('seconds') if a and arm=='WEIGHTED_GRAPH' else None,
                    'cached_assessment':{'from_slot':a['cache_of_slot'],**table_facts(cached)} if cached else None,
                    **table_facts(table)}
                report['rounds'].append(row)
            own=[r for r in report['rounds'] if r['project']==name and r['arm']==arm]
            p['arms'][arm].update(attempts=sum(r['actual_attempt'] for r in own),commits=len(ids)-1,
                component_movements=component_cost,entity_movements=entity_cost,
                generated_candidates=sum(r['generated'] for r in own),assessed_candidates=sum(r['assessed'] for r in own),
                hard_valid_candidates=sum(r['hard_valid'] for r in own),admissible_candidates=sum(r['admissible'] for r in own),
                generation_starts=sum(r['generation_starts'] for r in own),
                original_graph_wall_seconds=control['wall_seconds'] if arm=='WEIGHTED_GRAPH' else None,
                original_graph_cpu_seconds=control['cpu_seconds'] if arm=='WEIGHTED_GRAPH' else None)
            require(current.state_id==ids[-1],'reported_endpoint_differs_from_last_confirmed')
        llm=p['states'][p['arms']['WEIGHTED_LLM']['final_state_id']]
        graph=p['states'][p['arms']['WEIGHTED_GRAPH']['final_state_id']]
        p['final_Q_w_LLM_minus_GRAPH']=str(Fraction(llm['Q_w'])-Fraction(graph['Q_w'])) if state else None
        p['comparison_complete']=bool(state and state['closed']=='schedule_complete' and len(state['projects'][name]['attempts'])==3)
        report['projects'][name]=p
    return report


def markdown_table(rows, columns):
    return '| '+' | '.join(columns)+' |\n| '+' | '.join('---' for _ in columns)+' |\n'+''.join(
        '| '+' | '.join(str(r.get(c)).replace('|','\\|') for c in columns)+' |\n' for r in rows)


def tables(report):
    text='# Every scheduled round\n\n'+markdown_table(report['rounds'],['project','arm','attempt','outcome','parent_Q_w','confirmed_Q_w','committed_exact_gain','moved_components','moved_entities','generated','assessed','hard_valid','admissible','generation_starts'])
    text+='\n# Last confirmed endpoints and shared P0\n\n'+markdown_table(report['endpoints'],['project','arm','view','Q_w','Q_old','gain_Q_w_from_P0','SM','ICP','IFN','NED','absolute_crossing_sites','service_sizes'])
    text+='\n# Descriptive pairs\n\n'+markdown_table([{'project':n,'final_Q_w_LLM_minus_GRAPH':p['final_Q_w_LLM_minus_GRAPH'],'complete':p['comparison_complete']} for n,p in report['projects'].items()],['project','final_Q_w_LLM_minus_GRAPH','complete'])
    return text+'\nStatic call evidence overlaps the optimizer and these unchanged diagnostics. No held-out or business-quality validation. Timing stages differ; precomputed graph cost is retained, not zero-cost inference.\n'
