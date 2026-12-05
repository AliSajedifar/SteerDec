"""Opt-in safe selection over two saved genuine model-lineage proposals.

No search, model, consumer or evaluator is invoked. The mandatory caller-supplied
validator must authenticate original provenance and the saved delivery chain;
authorship strings alone never establish this. Defaults elsewhere are unchanged.
"""
from va.common import require
from va.external_eval import membership
from . import metric_search as base

MODE='SAFE_SAVED_LLM_PORTFOLIO_K_V1'

def select_saved_llm_portfolio(view, candidates, *, validate, include_new_hybrid=False):
    """Select from G17 incumbent and optional G15; retain all occurrence lineage.

Candidates have name, assignments, lineage, seed_authorship and status. A failed
G15 carries its failure with no deliverable assignments. validate(row) must
return True after checking the independently saved genuine delivery evidence.
"""
    require(callable(validate),'PORTFOLIO_AUTHENTICATOR_REQUIRED')
    require(type(include_new_hybrid) is bool,'EXPLICIT_HYBRID_OPT_IN')
    names=('G17','G15','HYBRID') if include_new_hybrid else ('G17','G15')
    require(1<=len(candidates)<=len(names),'TWO_PROPOSAL_SCOPE' if not include_new_hybrid else 'THREE_PROPOSAL_SCOPE')
    byname={r['name']:r for r in candidates}
    require(len(byname)==len(candidates) and 'G17' in byname and set(byname)<=set(names),'GENUINE_POOL_ONLY')
    require(byname['G17']['status']=='VALIDATED','VALIDATED_INCUMBENT_REQUIRED')
    rows=[];failures=[]
    for name in names:
        if name not in byname:continue
        item=byname[name]
        require(item['seed_authorship']==('AUTHENTICATED_NEW_LLM' if name=='HYBRID' else 'AUTHENTICATED_SAVED_LLM'),'CONTROL_EXCLUDED')
        if item['status']!='VALIDATED':
            require(name!='G17' and item.get('failure'),'DECLARED_CANDIDATE_FAILURE_REQUIRED')
            failures.append(dict(name=name,status=item['status'],failure=item['failure']));continue
        require(validate(item) is True,'SAVED_GENUINE_CHAIN_NOT_AUTHENTICATED')
        m=membership(item['assignments'],view['population']);g={}
        for u,s in m.items():g.setdefault(s,[]).append(u)
        c=base.cut(g.values())
        rows.append(dict(name=name,cut=c,metrics=base.score(view,c),lineage=item['lineage']))
    anchor=next(r for r in rows if r['name']=='G17');unique={};occurrences={}
    for row in rows:
        key=row['cut']['partition_identity'];unique.setdefault(key,row)
        occurrences.setdefault(key,[]).append(dict(name=row['name'],lineage=row['lineage']))
    scales=(1.0,1.0,len(view['population'])/3.0)
    selected,admission=base.choose(list(unique.values()),anchor,scales)
    return dict(mode=MODE+'_WITH_NEW_HYBRID' if include_new_hybrid else MODE,incumbent=anchor,selected=selected,candidates=rows,occurrences=occurrences,
        admission=admission,scales=scales,coverage=f'{len(rows)}/{len(names)}',failures=failures,
        explored_K=sorted({r['cut']['K'] for r in rows}),scope='TWO_SAVED_PLUS_ONE_NEW_MODEL_LINEAGE' if include_new_hybrid else 'TWO_SAVED_MODEL_PROPOSALS_ONLY',
        reason='UNCHANGED_NO_SAFE_PORTFOLIO_GAIN' if selected['cut']==anchor['cut'] else 'SAFE_RAW_PARETO_GAIN')
