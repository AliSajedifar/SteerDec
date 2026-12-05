"""Fixed-K Pareto refinement of one authenticated saved seed.

This is a separate versioned adapter. It does not call the ten-K bank API,
construct a hierarchy, choose K, inspect controls, or invoke a model/evaluator.
All ownership changes below are deterministic CPU decisions.
"""
import math
import os
import tempfile
import time
import traceback
from pathlib import Path
from va.common import raw, sha, require
from va.external_eval import membership
from . import metric_search as base, exact_trials, search_runtime
from .storage import publish as portable_publish

METHOD = 'LLM_SEEDED_FIXED_K_PARETO_REFINEMENT_V1'
LIMITS = dict(movements=15, operations=15, trials=250000, seconds=600)
PRACTICAL_PROFILE = 'PRACTICAL_FIXED_K_N_V1'
COUNTERS = ('logical_trials_examined', 'fully_scored_trials',
            'exact_early_rejections', 'IFN_rejections', 'ICP_rejections')


def profile_limits(profile, population):
    """Explicit optional resource profile; the legacy default is unchanged.

    Population is the authenticated exactly-once unit-TYPE count, not an
    independently supplied allowance. N covers the whole request from its seed.
    """
    require(type(population) is int and population > 0, 'PROFILE_POPULATION')
    require(profile is None or type(profile) is str and profile == PRACTICAL_PROFILE,
            'UNKNOWN_REFINEMENT_PROFILE')
    return dict(LIMITS) if profile is None else dict(LIMITS, movements=population, operations=population)


def publish(path, value, *, before_commit=None):
    """Use the shared publisher, or atomic no-replace rename on Windows.

    Windows os.rename refuses an existing destination. This preserves create-once
    publication where sandboxed Windows disallows the shared hard-link primitive.
    A unique, fsynced temporary file is never accepted as a committed receipt.
    """
    if os.name != 'nt':
        return portable_publish(path,value,before_commit=before_commit)
    path=Path(path);body=raw(value);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        require(path.read_bytes()==body,'PROTECTED_OUTPUT_CHANGED:'+str(path));return sha(body)
    fd,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.part',dir=path.parent)
    part=Path(name)
    with os.fdopen(fd,'wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
    require(part.read_bytes()==body,'PUBLISH_READBACK')
    if before_commit:before_commit()
    try:os.rename(part,path)
    except FileExistsError:
        require(path.read_bytes()==body,'PROTECTED_OUTPUT_RACE');part.unlink()
    require(path.read_bytes()==body,'PUBLISH_FINAL_READBACK')
    return sha(body)


def eligible(values, parent, initial):
    return base.safe(values, parent) and base.strict(values, parent) and base.safe(values, initial)


def candidate_rank(values, parent, n, k, charge, partition, operation):
    gains = base.gains(values, parent, (1, 1, n/k))
    return (-min(gains), -sum(gains), charge, partition, operation)


def canonical_bijection(candidate, stable):
    """Canonical labels are presentation only; stable handles never get renamed."""
    result = {}
    for i, group in enumerate(candidate['groups'], 1):
        handles = {stable[u] for u in group}
        require(len(handles) == 1, 'STABLE_SERVICE_SPLIT')
        result[next(iter(handles))] = f'S{i:02d}'
    require(len(result) == candidate['K'], 'STABLE_SERVICE_BIJECTION')
    return result


def operation(state, changes, stable):
    idx_to_handle = {state.owner[u]: stable[u] for u in state.nodes}
    return tuple((u, stable[u], idx_to_handle[dest]) for u, dest in sorted(changes.items()))


def neighborhood(state, kind, cap, stable):
    """Canonical TYPE order and initial canonical service-handle order."""
    if kind == 'TRANSFER':
        order = sorted(range(state.k), key=lambda i: next(stable[u] for u in state.nodes if state.owner[u] == i))
        for u in state.mutable:
            if state.sizes[state.owner[u]] > 1:
                for b in order:
                    if b != state.owner[u] and state.sizes[b] < cap:
                        yield {u: b}
    else:
        yield from state.neighborhood(kind, cap)


def hard_check(view, candidate, cap, k, stable, pinned, host_check):
    m = membership(candidate['assignments'], view['population'])
    require(candidate == base.cut(candidate['groups']) and candidate['K'] == k, 'FIXED_K_CUT')
    require(type(cap) is int and all(1 <= n <= cap for n in candidate['sizes']), 'FIXED_K_MASS')
    require(set(m) == set(stable), 'STABLE_POPULATION')
    canonical_bijection(candidate, stable)
    require(all(stable[u] == original for u, original in pinned.items()), 'ZERO_DEGREE_MOVED')
    host_check(candidate)


def refine_saved_seed(view, assignments, cap, host_check, output, *, limits=None, clock=time.monotonic, profile=None,
                      seed_authorship='AUTHENTICATED_SAVED_LLM'):
    """One non-resumable request; interruption never commits an unfinished scan.

    The caller authenticates bytes and lineage before entering. Reduced limits
    and injected clocks exist for synthetic qualification, never budget expansion.
    Create-once ENTRY prevents any silent repeat of a real request.
    """
    require(seed_authorship in ('AUTHENTICATED_SAVED_LLM', 'CONDITIONAL_RANDOM_ACTIVE_SEED',
                               'CPU_CONTROL_SAME_K_CUT'), 'UNKNOWN_SEED_AUTHORSHIP')
    output = Path(output)
    require(not (output/'ENTRY.json').exists(), 'REFINEMENT_ALREADY_ENTERED_NO_REDISPATCH')
    owners = membership(assignments, view['population'])
    allowed = profile_limits(profile, len(owners))
    limits = dict(allowed if limits is None else limits)
    require(set(limits) == set(LIMITS), 'REFINEMENT_LIMIT_SCHEMA')
    for key, value in limits.items():
        require(type(value) in ((int,float) if key == 'seconds' else (int,)) and math.isfinite(value)
                and 0 <= value <= allowed[key], 'REFINEMENT_LIMIT_EXPANSION')
    runtime = search_runtime.practical(limits['seconds']) if limits['seconds'] else None
    groups = {}
    for u, s in owners.items(): groups.setdefault(s, []).append(u)
    seed = base.cut(groups.values()); k = seed['K']; n = len(owners)
    require(k >= 2, 'REFINEMENT_K_AT_LEAST_TWO')
    stable = {u:f'H{i:02d}' for i,g in enumerate(seed['groups'],1) for u in g}
    original_labels = {stable[u]:owners[u] for u in owners}
    initial = base.score(view, seed)
    mutable = {u for a,b,c in view['graph']['positive_pairs'] if a != b for u in (a,b)}
    pinned = {u:s for u,s in stable.items() if u not in mutable}
    hard_check(view, seed, cap, k, stable, pinned, host_check)
    request = dict(method=METHOD, seed_partition=seed['partition_identity'],
                   seed_assignments_sha256=sha(raw(assignments)), graph_sha256=sha(raw(view['graph'])),
                   population_sha256=sha(raw(sorted(view['population']))), K=k, N=n, cap=cap,
                   limits=limits, scales=[1,1,n/k], EPS=base.EPS, trial_backend=exact_trials.BACKEND,
                   runtime=runtime, stable_to_original_label=original_labels, pinned=pinned,
                   initial_metrics=initial, seed_authorship=seed_authorship,
                   move_authorship='DETERMINISTIC_CPU_OPTIMIZER', new_model_calls=0)
    if profile is not None:
        request['profile'] = profile
    request_hash = publish(output/'REQUEST.json', request)
    publish(output/'ENTRY.json', dict(request_sha256=request_hash, entered_epoch=time.time(), maximum_requests=1))
    started = clock(); candidate = seed; current = initial; charged = 0; accepted = 0; trials = 0
    totals = dict.fromkeys(COUNTERS, 0); kernels = 1; neighborhoods = []; chain = request_hash; stop = None
    failure = None
    try:
        while charged < limits['movements'] and accepted < limits['operations']:
            if clock()-started >= limits['seconds']: stop='SEARCH_TIME_PARTIAL'; break
            state = exact_trials.DeltaState(view, candidate); kernels += 1
            winner = None
            for kind in ('TRANSFER','EXCHANGE'):
                cost = 1 if kind == 'TRANSFER' else 2
                if charged+cost > limits['movements']: continue
                size = state.count(kind, cap)
                record = dict(ordinal=len(neighborhoods)+1, parent=candidate['partition_identity'], kind=kind,
                              size=size, examined=0, complete=False, remaining_movements=limits['movements']-charged)
                if size > limits['trials']-trials:
                    stop='WORK_LIMIT'; record['not_started']='FULL_NEIGHBORHOOD_EXCEEDS_REMAINING_WORK'
                    neighborhoods.append(record); publish(output/'neighborhoods'/f'{record["ordinal"]:03d}.json',record); break
                best = None
                for changes in neighborhood(state, kind, cap, stable):
                    if clock()-started >= limits['seconds']: stop='SEARCH_TIME_PARTIAL'; break
                    trials += 1; record['examined'] += 1
                    values = state.trial(changes, current, initial)
                    if values is None or not eligible(values,current,initial): continue
                    child = state.materialize(changes); op = operation(state,changes,stable)
                    key = candidate_rank(values,current,n,k,cost,child['partition_identity'],op)
                    if best is None or key < best['rank']:
                        best = dict(cut=child,metrics=values,operation=op,rank=key,charge=cost,kind=kind)
                if stop is None:
                    require(record['examined']==size,'COMPLETE_NEIGHBORHOOD_COUNT')
                    # Include the last trial in the watchdog. Do not commit when it expired.
                    if clock()-started >= limits['seconds']: stop='SEARCH_TIME_PARTIAL'
                record['complete'] = stop is None
                record['best_eligible_partition'] = best['cut']['partition_identity'] if best else None
                neighborhoods.append(record); publish(output/'neighborhoods'/f'{record["ordinal"]:03d}.json',record)
                if stop: break
                if best is not None: winner=best; break
            for key in COUNTERS: totals[key] += state.counters[key]
            if stop: break
            if winner is None: stop='NO_ADMISSIBLE_MOVE'; break
            checked = base.score(view,winner['cut']); kernels += 1
            base.check_agreement(checked,winner['metrics'])
            require(all(abs(checked[key]-winner['metrics'][key]) <= base.EPS for key in ('B','T')), 'METRIC_WEIGHT_AGREEMENT')
            require(eligible(checked,current,initial),'PARETO_COMMIT_VIOLATION')
            new_stable = stable.copy()
            for u, source, target in winner['operation']:
                require(stable[u]==source and source != target and u in mutable,'CHARGED_REAL_MOVEMENT')
                new_stable[u] = target
            require(sum(new_stable[u]!=stable[u] for u in stable)==winner['charge'],'MOVEMENT_CHARGE')
            hard_check(view,winner['cut'],cap,k,new_stable,pinned,host_check)
            receipt = dict(ordinal=accepted+1, previous_receipt_sha256=chain, parent=candidate['partition_identity'],
                           child=winner['cut']['partition_identity'], operation=winner['operation'],kind=winner['kind'],
                           charge=winner['charge'],cumulative_movements=charged+winner['charge'],metrics=checked,
                           delta_agreement=True,parent_and_seed_pareto=True,rank=winner['rank'],
                           canonical_bijection=canonical_bijection(winner['cut'],new_stable),
                           completed_neighborhood=neighborhoods[-1]['ordinal'],logical_trials=trials)
            chain = publish(output/'transitions'/f'{accepted+1:03d}.json',receipt)
            candidate = winner['cut']; current = checked; stable = new_stable
            charged += winner['charge']; accepted += 1
        if stop is None: stop='BOUNDED_COMPLETE'
    except BaseException as exc:
        stop='FAILURE'; failure=dict(error=repr(exc),traceback=traceback.format_exc())
        # Include already examined trials even if the trial/kernel/publisher failed.
        if 'state' in locals():
            totals['logical_trials_examined']=trials
    reason = 'FAILURE_RETAINED_VERIFIED_INCUMBENT' if failure else 'PARETO_GAIN' if accepted else 'UNCHANGED_NO_PARETO_GAIN'
    result = dict(method=METHOD,stop=stop,reason=reason,
                  seed_partition=seed['partition_identity'],final=candidate,metrics=current,
                  stable_owners=stable,canonical_bijection=canonical_bijection(candidate,stable),
                  moved_TYPEs=sorted(u for u in stable if stable[u] != next(f'H{i:02d}' for i,g in enumerate(seed['groups'],1) if u in g)),
                  cumulative_movements=charged,accepted_operations=accepted,logical_trials=trials,
                  backend_diagnostics=totals,authoritative_kernel_calls=kernels,chain_tip=chain,
                  search_seconds=clock()-started,failure=failure,request_sha256=request_hash)
    if profile is not None:
        result['profile'] = profile
    require(charged<=limits['movements'] and accepted<=limits['operations'] and trials<=limits['trials'],'BUDGET_ACCOUNTING')
    if stop != 'FAILURE':
        require(totals['logical_trials_examined']==trials==totals['fully_scored_trials']+totals['exact_early_rejections'],'TRIAL_ACCOUNTING')
        require(totals['exact_early_rejections']==totals['IFN_rejections']+totals['ICP_rejections'],'EARLY_REJECTION_ACCOUNTING')
    publish(output/'RESULT.json',result)
    return result
