"""Opt-in finite direct TYPE chains; no host choice of a free membership."""
from .common import require,raw,sha,decode

PROFILE='readable-saved-plan-v1'
AUTHORSHIP='INHERITED_AUTHENTICATED_MODEL_ROLES_NEW_MODEL_TYPE_SELECTIONS_PLUS_OPTIONAL_MODEL_PATCHES'
EXPLANATION='Output {stage_sha256,members:{id:<TYPE handle>,next:<next member object or null>}}. Emit actual eligible TYPE handles in strictly increasing displayed order. Choose any legal number of distinct handles; cardinality is the chain length. The final next is null. No count field or skip token is emitted. This permits every noncontiguous subset. Positions are identity bookkeeping, never a grouping recommendation.\n'

def subset_schema(proof):
    from .feasible_initializer import bounds
    a=proof['eligible_members'];n=len(a);lo=proof['lower'];hi=proof['upper'];defs={}
    require(n==proof['r'] and (lo,hi)==bounds(n,proof['q'],proof['cap']),'DIRECT_PROOF_BOUNDS')
    require(a==sorted(a) and len(a)==len(set(a)) and all(type(x) is str for x in a),'DIRECT_ELIGIBLE_ORDER')
    def ref(i,c):
        require(c<=hi and c+n-i>=lo,'UNINHABITED_STATE')
        name=f'f{i}c{c}'
        if name not in defs:
            if c==hi or i==n:
                require(lo<=c<=hi,'LEGAL_NULL_BASE');value=dict(type='null')
            else:
                branches=[]
                # Emit this TYPE if its suffix can still finish the legal chain.
                if c+1+n-i-1>=lo:
                    branches.append(dict(type='object',properties=dict(id=dict(const=a[i]),next=ref(i+1,c+1)),required=['id','next'],additionalProperties=False))
                # Skip only in the grammar: no host membership and no skip token.
                if c+n-i-1>=lo:branches.append(ref(i+1,c))
                require(branches,'NO_EMPTY_ALTERNATIVE')
                value=branches[0] if len(branches)==1 else dict(anyOf=branches)
            defs[name]=value
        return {'$ref':'#/definitions/'+name}
    members=ref(0,0)
    return dict(type='object',properties=dict(stage_sha256=dict(const=proof['stage_sha256']),members=members),required=['stage_sha256','members'],additionalProperties=False,definitions=defs)

def subset_value(proof, selected):
    """Qualification encoder only; preserves input order, even invalid fixtures."""
    chain=None
    for handle in reversed(selected):chain=dict(id=handle,next=chain)
    return dict(stage_sha256=proof['stage_sha256'],members=chain)

def decode_subset(value,proof):
    require(type(value) is dict and set(value)=={'stage_sha256','members'} and value['stage_sha256']==proof['stage_sha256'],'DIRECT_STAGE_OR_FIELDS')
    order={h:i for i,h in enumerate(proof['eligible_members'])};selected=[];last=-1;node=value['members']
    while node is not None:
        require(type(node) is dict and set(node)=={'id','next'},'DIRECT_NODE_FIELDS')
        h=node['id'];require(type(h) is str and h in order and order[h]>last,'DIRECT_KNOWN_STRICTLY_INCREASING')
        selected.append(h);last=order[h];require(len(selected)<=proof['upper'],'DIRECT_UPPER_BOUND');node=node['next']
    require(proof['lower']<=len(selected)<=proof['upper'],'DIRECT_CARDINALITY')
    require(proof['q']-1<=proof['r']-len(selected)<=(proof['q']-1)*proof['cap'],'DIRECT_RESIDUAL_FEASIBILITY')
    return selected

def inherited_catalog(plan,expected_sha256):
    from .feasible_initializer import validate_catalog
    require(sha(raw(plan))==expected_sha256,'INHERITED_PLAN_FILE_BINDING')
    require(all(type(plan.get(k)) is str and len(plan[k])==64 for k in ('source_archive_sha256','source_canonical_sha256','catalog_sha256','raw_plan_response_sha256')),'INHERITED_PLAN_PROVENANCE')
    require(plan['source_member']==f"model/{plan['subject']}/INIT.refs.json",'INHERITED_PLAN_MEMBER')
    require(sha(plan['raw_plan_response'].encode())==plan['raw_plan_response_sha256'],'INHERITED_RAW_PLAN')
    catalog=validate_catalog(decode(plan['raw_plan_response']))
    require(catalog==plan['catalog'] and sha(raw(catalog))==plan['catalog_sha256'],'INHERITED_CATALOG')
    return catalog
