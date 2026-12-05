"""B4-PIPELINE-FIX-1: detached closure and confirmed-prefix projection."""
from fractions import Fraction
from .common import raw

COMPLETED_STOPS=frozenset(('ROUND_LIMIT','MOVEMENT_BUDGET_EXHAUSTED',
    'START_BUDGET_EXHAUSTED','SCAN_BUDGET_EXHAUSTED','NATIVE_SCOPE_LIMIT',
    'CAPACITY_SKIPPED','STALLED_NO_NEW_EVIDENCE','ABSTAINED'))

def confirmed_prefix(project,cold,folder,engine):
    """Never promote tentative round fields into a confirmed endpoint."""
    states=[cold['states'][0]];q={states[0]['state_id']:cold['imported_Q']}
    commits=[];rounds=[];errors=[];initial_confirmed=False
    try:
        if not project.get('states') or project['states'][0]!=states[0]:raise ValueError('Initial state differs from bound P0')
        initial_confirmed=True
        for r in project['rounds']:
            if r['status']!='FINALIZED':break
            if r['context']['parent_state_id']!=states[-1]['state_id']:raise ValueError('Confirmed parent linkage')
            c=r.get('commit');prior=Fraction(q[states[-1]['state_id']])
            if c:
                saved=engine.get(folder,c['reference'])
                if raw(saved)!=raw({k:v for k,v in c.items() if k!='reference'}):raise ValueError('Confirmed receipt content')
                v=c['receipt']['verification']
                if (c['context_id']!=r['context_id'] or c['child']!=project['states'][len(states)] or
                    Fraction(r['retained_Q'])!=v['Q_w'] or Fraction(r['committed_gain'])!=v['gain_Q_w'] or
                    v['Q_w']-prior!=v['gain_Q_w']):raise ValueError('Confirmed receipt/Q linkage')
                commits.append(dict(commit_id=r['id'],parent=states[-1],child=c['child'],evidence=c))
                states.append(c['child']);q[c['child']['state_id']]=str(v['Q_w'])
            elif Fraction(r['retained_Q'])!=prior or Fraction(r['committed_gain'])!=0:raise ValueError('No-commit Q linkage')
            rounds.append(r)
        if states!=project['states']:errors.append('Unconfirmed state suffix excluded')
    except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
        errors.append(type(exc).__name__+': '+str(exc))
    return dict(states=states,q=q,commits=commits,rounds=rounds,errors=errors,initial_confirmed=initial_confirmed)

def completion(state,project,audit,available,prefix):
    workflow_ended=state.get('status')=='COMPLETE'
    verified=audit.get('status')=='VERIFIED'
    prefix_available=available and audit.get('status')!='NOT_STARTED' and prefix['initial_confirmed']
    integrity=bool(prefix['errors']) or any(r.get('integrity_error') or r.get('status')=='BLOCKED_INTEGRITY' for r in project['rounds'])
    # A post-publication diagnostic error alone cannot invalidate a finalized state.
    postclosure=(state.get('stop')=='INTEGRITY_ERROR' and state.get('publication_error') and
                 project.get('status') in COMPLETED_STOPS and not integrity)
    eligible=(project.get('status') in COMPLETED_STOPS and
              (state.get('stop') in (None,'NATIVE_SCOPE_LIMIT') or bool(postclosure)) and
              len(prefix['rounds'])==len(project['rounds']) and not integrity)
    closed=prefix_available and workflow_ended and verified and eligible
    return dict(workflow_ended=workflow_ended,confirmed_prefix_available=prefix_available,
        terminal_audit_verified=verified,termination_eligible=bool(eligible),scientifically_closed=closed,
        comparison_status='COMPLETED' if closed else 'PARTIAL_CONFIRMED_PREFIX' if prefix_available else 'ENDPOINT_UNAVAILABLE',
        prefix_errors=prefix['errors'],postclosure_availability_error=state.get('publication_error'))
