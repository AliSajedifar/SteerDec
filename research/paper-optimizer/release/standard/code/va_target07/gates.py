"""Prospective packet gates and finite occurrence reservations."""
from pathlib import Path
from va.common import read,require
from va_struct_core import storage

EPS=1e-12
CEILINGS=dict(primary=20,diagnostic=30,bind=200,evaluator=10)


def dominated(a,e):
    return (e['SM']<=a['SM']+EPS and e['Static_ICP']>=a['Static_ICP']-EPS and e['IFN']>=a['IFN']-EPS
        and (e['SM']<a['SM']-EPS or e['Static_ICP']>a['Static_ICP']+EPS or e['IFN']>a['IFN']+EPS))


def stage1(rows):
    require(len(rows)==5,'FIVE_STAGE1_ROWS')
    complete=all(r.get('complete') is True for r in rows)
    checks=dict(complete_requests_and_metrics=complete,
        two_source_supported_improvements=sum(r.get('source_improved') is True for r in rows)>=2,
        no_major_regression=all(r.get('major_regression') is False for r in rows),
        no_pareto_dominated_selected=all(r.get('dominated') is False for r in rows),
        material_partition_change=any(r.get('changed') is True for r in rows))
    passed=all(checks.values())
    decision='PASS_STAGE1' if passed else ('INCONCLUSIVE' if not complete else 'NO_MATERIAL_GAIN' if not checks['material_partition_change'] else 'REJECT_DEVELOPMENT_CANDIDATE')
    return dict(checks=checks,passed=passed,decision=decision,next_stage='STAGE2' if passed else 'NOT_SCHEDULED_AFTER_FUTILITY_GATE')


def stage2(rows):
    checks=dict(all_thirty_complete=len(rows)==5 and all(r['completed']==6 for r in rows),
        no_more_K_switches=all(r['E_switches']<=r['A_switches'] for r in rows),
        selected_disagreement_tolerance=all(r['E_mean']-r['A_mean']<=.01 for r in rows))
    return dict(checks=checks,passed=all(checks.values()),tolerance=.01)


def reserve(plan,kind,occurrence):
    require(kind in CEILINGS,'KNOWN_WORK_KIND')
    cells=plan['cells'][kind];require(occurrence in cells,'FROZEN_PLANNED_CELL')
    root=Path(plan['task_root']);cell=cells[occurrence]
    if cell['stage']>=2:require(read(root/'STAGE1_GATE.json')['passed'] is True,'STAGE1_GATE_REQUIRED')
    if cell['stage']>=3:require(read(root/'STAGE2_GATE.json')['passed'] is True,'STAGE2_GATE_REQUIRED')
    folder=root/'reservations'/kind;folder.mkdir(parents=True,exist_ok=True)
    require(len(list(folder.glob('*.json')))<CEILINGS[kind],'REAL_WORK_CEILING')
    path=folder/(occurrence+'.json');require(not path.exists(),'NO_REAL_RETRY_OR_UNKNOWN_REPLAY')
    storage.publish(path,dict(kind=kind,occurrence_id=occurrence,cell=cell,state='RESERVED_UNKNOWN_UNTIL_ENTRY'))
    return cell
