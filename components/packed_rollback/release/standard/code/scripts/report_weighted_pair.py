"""Post-close fixed diagnostics. Separate process; no generation or selection authority."""
import argparse
from fractions import Fraction
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from steerdec.postrun_evaluation import EvaluationView, METRICS
from steerdec.postrun_lexical import LexicalView
from steerdec.postrun_lexical_report import compare_fixed
from steerdec.v3_turbomq import canonical_json
from steerdec.weighted_pair_bundle import load_bundle
from steerdec.weighted_episode import run_episode
from steerdec.weighted_pair_report import build_report, tables
from steerdec.weighted_pilot import write_new


def evaluate_closed(bundle, state, failure=None):
    report=build_report(bundle,state,failure=failure)
    for name,p in report['projects'].items():
        lexical=LexicalView(bundle['views'][name]);v=lexical.to_dict();indices={e:i for i,e in enumerate(v['entity_ids'])}
        binding=bundle['legacy_bindings'][name];coverage=dict(binding['coverage']);coverage.pop('affected_entities_by_revision')
        calls=tuple((indices[r['observation']['source_id']],indices[r['target_id']]) for r in v['records'] if r.get('origin')=='legacy_resolved_receiver')
        config=bundle['model_inputs'][name]['original']['context']['configuration']
        legacy=EvaluationView(v['preparation_id'],canonical_json(config),calls,canonical_json(binding['binding']),canonical_json(coverage))
        assert legacy.identity==binding['view_id']
        arms={arm:{'closed':True,'last_confirmed_state_id':a['final_state_id'],
                   'states':[{'revision':i,'state':p['states'][sid]['state'],'Q':p['states'][sid]['Q_old']} for i,sid in enumerate(a['state_ids'])]}
              for arm,a in p['arms'].items()}
        compared=compare_fixed(legacy,lexical,arms)
        p['evaluator_ids']={k:compared[k] for k in ('legacy_view_id','lexical_view_id','enriched_evaluation_view_id')}
        for sid,r in compared['states'].items():
            for key in ('legacy','enriched','accounting'):p['states'][sid][key]=r[key]
        for arm,sid in [('P0',p['P0'])]+[(a,v['final_state_id']) for a,v in p['arms'].items()]:
            r=p['states'][sid]
            for view in ('legacy','enriched'):
                report['endpoints'].append({'project':name,'arm':arm,'view':view,'state_id':sid,
                    'Q_w':r['Q_w'],'Q_old':r['Q_old'],'gain_Q_w_from_P0':str(Fraction(r['Q_w'])-Fraction(p['states'][p['P0']]['Q_w'])),
                    **{m:r[view][m]['value'] for m in METRICS},'absolute_crossing_sites':r['accounting'][view]['between_sites'],
                    'service_sizes':r[view]['service_sizes']})
    report['diagnostics_status']='BOTH_FROZEN_VIEWS_AFTER_CLOSURE'
    return report


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--input-zip',required=True);parser.add_argument('--published-sha',required=True)
    parser.add_argument('--ledger',required=True);parser.add_argument('--output',required=True);args=parser.parse_args()
    bundle=load_bundle(args.input_zip,args.published_sha)
    # A completed rerun reads only; an interrupted invocation closes before metrics.
    state=run_episode(bundle['model_inputs'],args.ledger,None,None,bundle['binding'],enabled=True)
    report=evaluate_closed(bundle,state);root=Path(args.output);root.mkdir(parents=True,exist_ok=False)
    write_new(root/'REPORT.json',report);(root/'TABLES.md').write_text(tables(report),encoding='utf-8')


if __name__=='__main__':main()
