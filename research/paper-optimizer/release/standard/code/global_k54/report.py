"""English report of actual sealed outputs; never a selection policy."""
from .common import METRICS
def f(x):return 'N/A' if x is None else f'{x:.9g}' if isinstance(x,(float,int)) else str(x)
def render(o):
 rec=o['RECOMMENDATION.json'];rows=rec['primary_results'];dec=rec['valid_choices'];base=o['BASELINES.json'];cmp=o['METRIC_COMPARISONS.json'];cost=rec['costs'];rep=o['REPEAT_ANALYSIS.json'];exe=o['SOURCE_AND_EXECUTION.json']
 lines=['# Task54: current monolith, one K, one fresh baseline','',
 '| Project | N | Allowed K | Decision | Chosen / occupied K | SM | ICP | IFN | NED 5-20 | NED R | Largest TYPEs / share | Top-two TYPEs / share |',
 '|---|---:|---|---|---|---:|---:|---:|---:|---:|---|---|']
 for s,r in rows.items():
  d=dec[s+'__primary'];lines.append('| '+' | '.join(map(str,[s,d['N'],'..'.join(map(str,d['allowed_range'])),d['decision_source'],f"{d['chosen_K']} / {d['occupied_K']}"]+[f(r[m]) for m in METRICS]+[f"{r['largest_TYPEs']} / {f(r['largest_share'])}",f"{r['top_two_TYPEs']} / {f(r['top_two_share'])}"]))+' |')
 lines+=['','All ten rows are the actual fresh primary outputs. No historical output replaces a weak result, and neither repeat replaces its primary. Every output is BASELINE_EXPORT_ONLY; consumer validation NOT_RUN.','',
 '| Run | Full canonical membership hash | Sorted service sizes |','|---|---|---|']
 for key,b in base.items():lines.append(f"| {key} | `{b['canonical_partition_hash']}` | {b['sizes']} |")
 lines+=['','## Contract correctness and architectural quality','',
 f"The source-descriptor method completed {cost['fresh_K_calls']} fresh K calls, {cost['constructor_executions']} actual direct constructions, {cost['repair_executions']} repairs and {cost['sealed_outputs']} final outputs. {cost['successful_Qwen_decisions']} choices were mechanically valid Qwen decisions; {cost['host_fallbacks']} used the declared host sqrt fallback. All occupied Ks exactly equal their immutable chosen Ks, with complete exactly-once TYPE ownership and no empty services.",
 '']
 for ref,label in [('vs_original_P0','original P0'),('vs_Task50','accepted Task50')]:
  q=rec['quality'][ref];lines.append(f"Against {label}: {len(q['strict_official_improvements'])}/10 fresh primaries meet the unchanged official no-regression improvement rule; {len(q['strictly_dominated_outputs'])}/10 are strictly dominated by the reference; {len(q['tradeoffs'])}/10 have tradeoffs. Improvements: {q['strict_official_improvements'] or 'none'}. Dominated outputs: {q['strictly_dominated_outputs'] or 'none'}. Tradeoffs: {q['tradeoffs'] or 'none'}.")
 if len(rec['quality']['vs_Task50']['strict_official_improvements'])==10:
  lines+=['','This run improved every accepted reference under the unchanged official columns. That is a measured result on these known projects, not proof of optimal architecture or generalization.']
 else:
  lines+=['','The one-K contract succeeded mechanically, but the results do not establish consistently better baselines than the accepted research references. The actual regressions and tradeoffs below are part of this method result; preserved historical good outputs are not counted as fresh successes.']
 lines+=['','## K choices and source boundary','',
 'The domain is max(3, ceil(0.5*sqrt(N))) through min(30, N, floor(1.5*sqrt(N))) using unrounded sqrt(N). The model returns only k. No architectural rationale was requested or inferred from its response.','',
 '| Run | sqrt(N) | Allowed | Returned model value | Chosen K | Relative position in band |','|---|---:|---|---|---:|---:|']
 for key,x in o['K_DECISIONS.json']['runs'].items():
  d=x['decision'];bb=d['domain'];position=(d['chosen_K']-bb['lo'])/(bb['hi']-bb['lo']) if bb['hi']>bb['lo'] else None
  lines.append(f"| {key} | {f(bb['sqrt_N'])} | {bb['lo']}..{bb['hi']} | {d['model_value']} | {d['chosen_K']} | {f(position)} |")
 lines+=['',
 'The builder takes an explicit unassigned Parser-B descriptor and one global configuration. All source facts, TYPE inventory, declared graph, package aggregation, C0 vectors and model profile were reconstructed for each run. Immutable Parser-B parsing caches and model weights were reused; no Java parser was rerun. No subject-name-based K or ownership lookup exists. Run labels occur only in the experiment harness and receipts.',
 '',
 'The source-root interface authenticates an exact source slice against an explicitly supplied compatible Parser-B cache. A fresh arbitrary-source Java parse is not implemented by this available route: the existing preparation adapter consumes published Parser-B packages and invokes native materialization, which this task forbids. That limitation is explicit in the API and PREPARATION_LIMITATION.json. These twelve runs used the legitimate generic source-descriptor route; they were not relabeled fresh parses.',
 '',
 'The builder closure contained source inputs and fixed source/provider code, with no historical result archives, P0, Task50 assignments, candidate banks or metric-driven selection. Descriptors are explicitly unassigned; their technical placeholder/future-profile fields are never used. Model text contains only current N/domain, complete inventory, package calls, bounded original declarations and current omissions. Task40B reversible rendering with lossless omission-count factoring is used globally and checked for exact decoding before dispatch. All ten initial framed requests fit before the first K call.',
 '',
 'C0 uses the original full bounded fact strings without generated prose or repeated selected facts, the inherited unsorted CSR summation order, raw-TF/smooth-IDF/L2 float64 vectors and each current channel\'s positive off-diagonal linear p95. The sole matrix is 0.5 structural plus 0.5 semantic. Direct agglomeration materializes only the chosen-K vector; fixed two-sweep repair retains nonempty K and half-N cap. The pre-repair state has no official metric evaluation or competing export.',
 '',
 f"All twelve final seals existed by {o['VERIFICATION.json']['all_sealed_UTC']}. Historical report access began at {o['VERIFICATION.json']['historical_access_UTC']}; official final-only evaluation began at {o['VERIFICATION.json']['evaluation_started_UTC']}. Source/TYPE/graph comparability checks are in VERIFICATION.json. No evaluation value flowed back into construction.",
 '', '## Actual gains and regressions','',
 'Signed delta is fresh minus reference. Relative percent is 100*delta/reference only for positive references; otherwise N/A. Percentage points apply to ICP, NED and concentration shares. Higher SM is favorable; lower ICP, IFN and both NED views are favorable. The two NED columns are one family. Historical comparisons describe quality; they do not choose the Task54 output.']
 for s in rows:
  r=rows[s];lines+=['',f'### {s}', '',f"Actual K={r['K']}, R={r['R']}, IFN=R/K={f(r['IFN'])}; B={f(r['B'])}, T={f(r['T'])}, ICP=B/T={f(r['Static_ICP'])}. Sizes {r['sizes']}; largest {r['largest_TYPEs']} ({f(100*r['largest_share'])}%), top two {r['top_two_TYPEs']} ({f(100*r['top_two_share'])}%). These are observed granularity and concentration symptoms, not proof that K caused an improvement or loss. Package mixing alone is not proof of an incorrect business boundary."]
  for ref in ('vs_original_P0','vs_Task50'):
   c=cmp[s+'__primary'][ref];lines+=['',f'**{ref}**','', '| Field | Reference | Fresh | Delta | Relative % | Percentage points |','|---|---:|---:|---:|---:|---:|']
   for m,v in c['fields'].items():lines.append('| '+' | '.join([m,f(v['A']),f(v['B']),f(v['signed_delta']),f(v['relative_change_percent']),f(v.get('percentage_point_change'))])+' |')
   lines.append(f"\nSorted sizes: {c['sorted_group_sizes']['A']} -> {c['sorted_group_sizes']['B']}. IFN ratio explanation: R {c['IFN_explanation']['R_A']} -> {c['IFN_explanation']['R_B']}, K {c['IFN_explanation']['K_A']} -> {c['IFN_explanation']['K_B']}; denominator-only change: {c['IFN_explanation']['denominator_only']}.")
 lines+=['','## Fresh repeatability','', '| Project | Primary K | Repeat K | Exact membership | ARI | Minimum aligned TYPE moves | Changed co-membership pairs |','|---|---:|---:|---|---:|---:|---:|']
 for s,r in rep.items():
  m=r['membership'];lines.append('| '+' | '.join(map(str,[s,r['primary_K'],r['repeat_K'],m['exact_complete_membership'],f(m['ARI']),m['minimum_aligned_TYPE_moves'],m['changed_unordered_comembership_pairs']]))+' |')
 for s,r in rep.items():
  lines+=['',f"{s}: request identical={r['request_identical']}, reconstructed source features identical={r['source_features_identical']}, matrix identical={r['matrix_identical']}. Primary hash `{r['primary_hash']}`; repeat hash `{r['repeat_hash']}`.", '', '| Field | Primary | Repeat | Delta | Relative % | Percentage points |','|---|---:|---:|---:|---:|---:|']
  for m,v in r['metric_size_changes']['fields'].items():lines.append('| '+' | '.join([m,f(v['A']),f(v['B']),f(v['signed_delta']),f(v['relative_change_percent']),f(v.get('percentage_point_change'))])+' |')
 lines+=['','Both repeats made a fresh dispatch after all ten primaries were sealed, rebuilt source features, and reran merge and repair even if K and affinity were identical. No response or membership cache was used. Two repeats do not establish universal stability.','', '## Actual costs and accounting','', '| Item | Actual |','|---|---:|']
 for k,v in cost.items():lines.append(f'| {k} | {f(v)} |')
 lines+=['','Source feature time includes authentication and reconstruction from the reused parse. Model loading is separate from request wall time. Debug template rendering and exact tokenizer checks do not generate model evidence. K_DECISIONS.json retains distinct raw returns and dispatch receipts. Representation, direct merges, repair and final official evaluation are separately timed. There is no TYPE-card generation, alternate-K or alternate-weight run, spectral run, native consumer/bind, initial Q or Optimizer/R2.','', '## Peer comparisons after sealing','',
 'Existing authenticated peer rows are compared using their compatible FULL-TYPE scope and displayed rounding half-width. NED views are not separate family votes; independent peer medians do not define a joint partition or imply a peer R. Incompatible and missing entries are labeled, not aggregated as wins. The old complete table is referenced in PEER_COMPARISONS.json.', '', '| Project | Peer | Scope | Metric | Peer displayed | Task54 | Delta | Relative % | pp | Outcome |','|---|---|---|---|---:|---:|---:|---:|---:|---|']
 for row in o['PEER_COMPARISONS.json']['new_rows']:
  for m,v in row['comparisons'].items():lines.append('| '+' | '.join([row['project'],row['method'],row['scope'],m,str(v.get('peer_displayed')),f(v.get('B',v.get('ours'))),f(v.get('signed_delta')),f(v.get('relative_change_percent')),f(v.get('percentage_point_change')),v.get('comparison_outcome',v.get('outcome','MISSING'))])+' |')
 lines+=['','## Recommendation and limits','',rec['recommendation'],'',*['- '+x for x in rec['limits']], '',
 'The compact archive contains exact new memberships in exports/, reproducible source features, deduplicated profiles/requests and twelve distinct returns, construction traces, full comparison magnitudes, code and verification. Full runtime evidence remains in the durable directory referenced by SOURCE_AND_EXECUTION.json. The laptop delivery/release receipt remains outside the sealed ZIP.']
 return '\n'.join(lines)+'\n'
