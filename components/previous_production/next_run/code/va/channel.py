"""Explicit per-run model wire context; canonical mathematical objects stay intact."""
from contextvars import ContextVar
from .common import require,sha,raw
from .evidence import safe_text
CURRENT=ContextVar('va_model_channel',default=None)
REVISION='full-B-readable-canonical-order-v1'

def bind(evidence):
    reverse={v:k for k,v in evidence['components'].items()};forward=dict(evidence['components'])
    entities=sorted(e for group in evidence['component_entities'].values() for e in group)
    for i,entity in enumerate(entities,1):
        if entity not in reverse:reverse[entity]='E'+str(i).zfill(5)
    require(len(set(reverse.values()))==len(reverse),'WIRE_ALIAS_COLLISION')
    value=dict(evidence=evidence,reverse=reverse,forward=forward,revision=REVISION,
               identity=sha(raw(dict(components=evidence['components'],entities=reverse,policy=evidence['policy']))))
    return CURRENT.set(value)
def reset(token):CURRENT.reset(token)

def projection_audit(view,cards):
    ctx=CURRENT.get()
    from .staged_view import VIEW,project
    from .full_tables import VIEW as FULL_VIEW,project as full_project
    from .budgeted_history import VIEW as BUDGET_VIEW
    if ctx is None or ctx['evidence']['version'] not in (VIEW,FULL_VIEW,BUDGET_VIEW):return None
    if ctx['evidence']['version'] in (FULL_VIEW,BUDGET_VIEW):project=full_project
    shown,_=present(view,cards)
    return project(shown)[1]
def vocabulary(universe,forbidden):
    ctx=CURRENT.get()
    if ctx is None:return universe,forbidden
    require(set(universe)==set(ctx['forward'].values()),'EXACT_MODEL_CHANNEL_UNIVERSE')
    return [ctx['reverse'][x] for x in universe],[[ctx['reverse'][x] for x in b] for b in forbidden]
def canonical_focus(ids,universe):
    ctx=CURRENT.get()
    if ctx is None:return ids
    require(all(x in ctx['forward'] for x in ids),'UNKNOWN_MODEL_FOCUS_HANDLE')
    value=[ctx['forward'][x] for x in ids]
    require(set(value)<=set(universe),'FOREIGN_MODEL_CHANNEL')
    return value
def display(value):
    ctx=CURRENT.get()
    if ctx is None:return value
    if isinstance(value,str):return ctx['reverse'].get(value,safe_text(value))
    if isinstance(value,list):return [display(x) for x in value]
    if isinstance(value,tuple):return [display(x) for x in value]
    if isinstance(value,dict):
        result={display(k):display(v) for k,v in value.items()}
        require(len(result)==len(value),'MODEL_ALIAS_KEY_COLLISION');return result
    return value
def present(view,cards):
    ctx=CURRENT.get()
    if ctx is None:return view,cards
    v=display(view);e=ctx['evidence']
    v['parent']['source_rule']='Bounded model cards; omitted detail retained, no retrieval.'
    v['parent']['legacy_provenance']='Selected Parser-B TYPE projection; native uncertainty retained.'
    v['model_channel']=dict(revision=REVISION,identity=ctx['identity'],all_atom_count=len(e['components']),
        handle_order='ascending canonical component ID; reversible storage binding',
        labels={k:card.split('\n')[0] for k,card in e['cards'].items()},
        source_policy=e['policy'],remaining_evidence='RETAINED_NOT_SHOWN; no retrieval tool')
    return v,e['cards']

def decision_text(view,default):
    ctx=CURRENT.get()
    from .budgeted_history import VIEW as BUDGET_VIEW,render as budget_render
    if ctx is not None and ctx['evidence']['version']==BUDGET_VIEW:return budget_render(view)
    from .full_tables import VIEW as FULL_VIEW,render as full_render
    if ctx is not None and ctx['evidence']['version']==FULL_VIEW:return full_render(view)
    from .staged_view import VIEW as STAGED_VIEW,render as staged_render
    if ctx is not None and ctx['evidence']['version']==STAGED_VIEW:return staged_render(view)
    from .compact_view import VIEW,render
    if ctx is not None and ctx['evidence']['version']==VIEW:return render(view)
    from .prefix_view import VIEW as PREFIX_VIEW,render as prefix_render
    if ctx is not None and ctx['evidence']['version']==PREFIX_VIEW:return prefix_render(view)
    return default

class NativeGate:
    def __init__(self,native):self.native=native
    def __getattr__(self,name):return getattr(self.native,name)
    def check(self,format_,universe,forbidden):
        u,b=vocabulary(universe,forbidden)
        return self.native.check(format_,u,b)


def card_text(cards,default):
    ctx=CURRENT.get()
    from .prefix_view import VIEW,render
    if ctx is not None and ctx['evidence']['version']==VIEW:return render(cards)
    return default


def focus_language():
    from steerdec import distinct_focus,count_tree_focus
    from .full_tables import VIEW
    from .budgeted_history import VIEW as BUDGET_VIEW
    ctx=CURRENT.get()
    return count_tree_focus if ctx is not None and ctx['evidence']['version'] in (VIEW,BUDGET_VIEW) else distinct_focus


def focus_system(system):
    if focus_language().REVISION=='six-distinct-count-tree-v2':
        old='using canonical component-ID strings, never an operation or destination. '
        require(system.count(old)==1,'COUNT_TREE_SYSTEM_FORMAT_BINDING')
        return system.replace(old,'using the explicitly defined six-member count tree over the complete canonical handle axis, never an operation or destination. ')
    return system
