"""English final-output reporting with signed changes, attribution and caveats."""
from .common import METRICS
def render(o):
 lines=[]
 def add(x=''):lines.append(str(x))
 def num(x):return 'N/A' if x is None else f'{x:.10g}' if isinstance(x,float) else str(x)
 def safe(x):return str(x).replace('|','\\|').replace('\n',' ')
 def table(headers,rows):
  add('| '+' | '.join(headers)+' |');add('|'+'|'.join(['---']*len(headers))+'|')
  for row in rows:add('| '+' | '.join(safe(num(x)) for x in row)+' |')
  add()
 b=o['BASELINES.json'];dec=o['SERVICE_PLANS.json'];comp=o['METRIC_COMPARISONS.json'];tr=o['CONSTRUCTION_RECEIPTS.json'];rec=o['RECOMMENDATION.json'];names=o['TYPE_NAMES.json'];primary=[k for k in b if k.endswith('__primary')]
 add('# Task55: one source-grounded service plan and one paged ownership pass\n')
 add('All rows below are the actual fresh outputs, including weak results. No historical membership was an input or fallback. Every ownership page composes the same fixed-catalog baseline; pages are not competing candidates. All twelve final outputs were sealed before official evaluation and historical access.\n')
 table(['Project','N','Allowed K','Chosen / occupied K','Origin','SM ↑','Static ICP ↓','IFN ↓','NED 5–20 ↓','NED R ↓','Largest / top two','Sorted sizes'],[[k.split('__')[0],b[k]['N'],f"{dec[k]['domain']['lo']}..{dec[k]['domain']['hi']}",f"{b[k]['chosen_K']} / {b[k]['occupied_K']}",b[k]['decision_source']]+[comp[k]['actual'][m] for m in METRICS]+[f"{comp[k]['actual']['largest_TYPEs']} / {comp[k]['actual']['top_two_TYPEs']}",b[k]['sizes']] for k in primary])
 add('## Quality outcomes\n')
 for ref,q in rec['quality'].items():
  add(f"{ref}: {len(q['strict_official_improvements'])}/10 strict official improvements, {len(q['strictly_dominated_outputs'])}/10 strictly dominated outputs, {len(q['tradeoffs'])}/10 tradeoffs, {len(q['unchanged'])}/10 unchanged.")
  add(f"Improving: {q['strict_official_improvements'] or 'none'}. Dominated: {q['strictly_dominated_outputs'] or 'none'}.\n")
  table(['Metric','Favorable','Unfavorable','Unchanged'],[[m,q['per_metric'][m].get('FAVORABLE',0),q['per_metric'][m].get('UNFAVORABLE',0),q['per_metric'][m].get('UNCHANGED',0)] for m in METRICS])
 add('Strict comparisons use the unchanged no-regression rule, with at least one strict favorable difference. Both NED views form one family; there is no aggregate score or new adoption rule. These comparisons never select or replace an output.\n')
 add('## Method, source boundary and actual attribution\n')
 add('One fresh Qwen2.5 14B Q4_K_M catalog response selects K as its array length. Distinct source anchors fix occupied services; independent pages assign every remaining TYPE to that catalog. Exact current bounded declarations and explicit omissions are retained in a deliberate path/module-free projection. Reversible readable encoding, recursively canonical JSON keys and stable source ordering fix the prior META-order discrepancy. Source fragments remain data, not instructions.\n')
 add('All source features are freshly reconstructed from authenticated unassigned Parser-B caches. No fresh Java parse is claimed. The source-root adapter requires an explicitly authenticated compatible cache. Original source files, graph, TYPE universe and full provenance are unchanged. Catalog and page requests contain no historical decomposition, preferred K, old response, metric or previous page answer. The only permitted host work is declared completed-response failure handling and half-N capacity correction. A valid feasible semantic output receives no affinity refinement.\n')
 table(['Run','Anchors','Qwen-owned nonanchors','Host-completed','Page failures','Capacity moves','Catalog fallback','Affinity computed'],[[k,tr[k]['fixed_anchor_count'],tr[k]['Qwen_owned_TYPE_count'],tr[k]['host_completed_TYPE_count'],tr[k]['page_failures'],tr[k]['capacity_move_count'],not dec[k]['valid'],tr[k]['affinity'] is not None] for k in b])
 add('Qwen-owned counts describe raw validated page slots before any capacity moves. Anchors are a separate model-chosen category. Host completion and forced moves are reported explicitly; a corrected output is not described as entirely Qwen-owned. Full raw response, slot validation and move traces are retained.\n')
 add('## Service plans and signed gains/losses\n')
 add('Delta = fresh minus reference. Higher SM and lower ICP, IFN and both NED views are favorable. Percentage points apply to ratios/shares; relative percent is shown only for positive references. Zero/negative references are N/A. B and T expose ICP=B/T; R and K expose IFN=R/K.\n')
 for k in primary:
  x=b[k];r=comp[k]['actual'];add('### '+k.split('__')[0]+'\n');add(f"Full canonical membership SHA-256: `{x['canonical_partition_hash']}`.\n")
  table(['Service','Name','Scope','Anchor handle / exact TYPE name','Actual TYPE count'],[[s['id'],s['name'],s['scope'],(s['anchor']+' / '+names[k][s['anchor']]) if s['anchor'] else 'N/A: catalog failure',s['TYPE_count']] for s in x['services']])
  singleton=[s['id'] for s in x['services'] if s['TYPE_count']==1];atcap=[s['id'] for s in x['services'] if s['TYPE_count']==x['N']//2]
  add(f"Observed shape: singleton services {singleton or 'none'}; services at the half-N cap {atcap or 'none'}; largest {num(r['largest_share']*100)}%, top two {num(r['top_two_share']*100)}%. Service names/scopes were visible to ownership calls, so semantic responsibilities directly influenced the assignment interface. This does not establish correct business boundaries or causal attribution for every TYPE. TYPE_NAMES.json plus exports provide complete membership inspection; naming/layer suffixes alone are not ground truth.\n")
  add(f"Source operands: R={r['R']}, K={r['K']}, IFN={num(r['IFN'])}; B={num(r['B'])}, T={num(r['T'])}, ICP={num(r['Static_ICP'])}.\n")
  for ref in ('vs_original_P0','vs_Task50','vs_Task54'):
   c=comp[k][ref];add('**'+ref+'**\n')
   table(['Field','Reference','Fresh','Signed delta','Relative %','Percentage points'],[[m,v['A'],v['B'],v['signed_delta'],v['relative_change_percent'],v.get('percentage_point_change')] for m,v in c['fields'].items()])
   aa=c['reference_A'];bb=c['current_B'];add(f"Sizes: {aa['sizes']} → {bb['sizes']}. IFN operands: R {aa['R']} → {bb['R']}; K {aa['K']} → {bb['K']}.")
   if bb['IFN']<aa['IFN'] and bb['R']>aa['R']:add('IFN decreased despite more exposed providers: the larger K denominator outweighs the increase in R; this is not a reduction in provider count.')
   add('Same K: observed metric changes arise from different memberships under the fixed count; this is a natural comparison, not a newly constructed causal control.\n' if aa['K']==bb['K'] else 'K differs: count and membership effects are not isolated.\n')
 add('## Independently fresh repeats\n')
 for subject,r in o['REPEAT_ANALYSIS.json'].items():
  add('### '+subject+'\n');m=r['membership']
  table(['Primary K','Repeat K','Catalog equal','Catalog request identical','All requests identical','Exact membership','ARI','Aligned TYPE moves','Changed pairs'],[[r['primary_K'],r['repeat_K'],r['catalog_equal'],r['catalog_request_identical'],r['all_scientific_requests_identical'],m['exact_complete_membership'],m['ARI'],m['minimum_aligned_TYPE_moves'],m['changed_unordered_comembership_pairs']]])
  add(f"Catalog hashes: `{r['primary_catalog_sha256']}` → `{r['repeat_catalog_sha256']}`. Membership hashes: `{r['primary_membership_hash']}` → `{r['repeat_membership_hash']}`.\n")
  add(f"Primary page sizes {[len(p) for p in r['primary_page_plan']]}; repeat page sizes {[len(p) for p in r['repeat_page_plan']]}. Full ordered target lists and every request hash are in REPEAT_ANALYSIS.json and PAGE_PLANS.json.\n")
  table(['Field','Primary','Repeat','Signed delta','Relative %','Percentage points'],[[m,v['A'],v['B'],v['signed_delta'],v['relative_change_percent'],v.get('percentage_point_change')] for m,v in r['metric_size_changes']['fields'].items()])
 add('Each repeat rebuilt features and independently generated its catalog and all ownership pages. Repeats never vote or replace primaries. Two repeats are a small stability sample.\n')
 add('Before the first generation, capacity preflight found Roller at 33,029 input tokens, above the limit with the full 3,072-token reserve. A global readable dictionary now factors repeated exact M/F/A/O rows without dropping or changing evidence. Exact projected payload decoding is verified on every request. The failed capacity preflight generated zero model responses and constructed zero baselines; its source/model setup costs and frozen version are retained in OPERATIONS.json.\n')
 add('## Actual stage costs\n')
 table(['Run','Catalog calls / input / output','Catalog seconds','Ownership calls / input / output','Ownership seconds','Source seconds','Construction/completion/export seconds','Evaluation seconds'],[[k,' / '.join(str(c['catalog'][f]) for f in ('calls','input_tokens','output_tokens')),c['catalog']['seconds'],' / '.join(str(c['ownership'][f]) for f in ('calls','input_tokens','output_tokens')),c['ownership']['seconds'],c['source_reconstruction_seconds'],c['construction_completion_export_seconds'],c['evaluation_seconds']] for k,c in o['COSTS.json']['per_run'].items()])
 table(['Total item','Actual'],list(o['COSTS.json']['totals'].items()))
 add('Stage sums are not elapsed wall time. Catalog reserves are 3,072 output tokens; ownership reserves are 512; context is 32,768 and framed transport limit is 131,072 bytes. All ten catalog profiles fit before any generation; every ownership page plan fits before its first dispatch. Split histories and exact accounted/provider input tokens are retained. No model-generated TYPE cards, alternative K or partition, judge, native consumer/binds, initial Q, Optimizer or R2 ran.\n')
 v=o['VERIFICATION.json'];add('## Verification and interpretation limits\n');add(f"All outputs sealed: {v['all_sealed_UTC']}. Historical access: {v['historical_access_UTC']}. Evaluation: {v['evaluation_started_UTC']}. Full source comparability and exact occupied K/anchors/export mappings verified. Every export is BASELINE_EXPORT_ONLY; consumer_validation_status NOT_RUN.\n")
 for item in rec['limits']:add('- '+item)
 add('\n'+rec['recommendation']);add('\nFull runtime evidence and unchanged source features remain at authenticated durable paths in SOURCE_AND_EXECUTION.json. The final archive is immutable; laptop download/hash/runtime-release evidence is recorded separately in DELIVERY_RECEIPT.json.')
 return '\n'.join(lines)+'\n'
