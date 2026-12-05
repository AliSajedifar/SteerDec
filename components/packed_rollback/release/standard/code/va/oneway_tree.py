"""Shared count-tree selection language; identical outbound domain, new sampling.

Subtrees depend on length/count only, not donor identity. There is exactly one
leaf per ordered eligible member. The model selects every occupied leaf and its
destination. This avoids the pinned converter's full-schema copy per unique ref.
"""
from functools import lru_cache
from .common import raw,sha,require
from . import oneway
REVISION='unit-single-overload-count-tree-v2'
KIND='MODEL_ONEWAY_COUNT_TREE'

def schema(proof):
    n=len(proof['eligible_members']);d=proof['required_departures'];defs={'destination':{'type':'string','enum':proof['destinations']}}
    require(0<d<=n and len(set(proof['eligible_members']))==n,'TREE_DOMAIN')
    def ref(n,d):
        name=f'n{n}d{d}'
        if name not in defs:
            if d==0:value={'type':'null'}
            elif d==n:value={'type':'array','minItems':n,'maxItems':n,'items':{'$ref':'#/definitions/destination'}}
            else:
                left=n//2;right=n-left
                value={'anyOf':[{'type':'array','items':[{'const':j},ref(left,j),ref(right,d-j)],'minItems':3,'maxItems':3}
                    for j in range(max(0,d-right),min(d,left)+1)]}
            defs[name]=value
        return {'$ref':'#/definitions/'+name}
    selection=ref(n,d)
    return {'type':'object','properties':{'base_sha256':{'const':proof['base_sha256']},'selection':selection},
            'required':['base_sha256','selection'],'additionalProperties':False,'definitions':defs}

def output_bound(proof):
    dest=max(len(raw(x).rstrip(b'\n')) for x in proof['destinations'])
    @lru_cache(None)
    def bound(n,d):
        if d==0:return 4
        if d==n:return 2+n*dest+max(0,n-1)
        a=n//2;b=n-a
        return max(4+len(str(j))+bound(a,j)+bound(b,d-j) for j in range(max(0,d-b),min(d,a)+1))
    return len(b'{"base_sha256":,"selection":}')+len(raw(proof['base_sha256']).rstrip(b'\n'))+bound(len(proof['eligible_members']),proof['required_departures'])

def apply(value,base,evidence,catalog,proof):
    from .initializer import validate_map
    require(oneway.prove(base,evidence,catalog)==proof,'TREE_PROOF_OR_BASE_CHANGED')
    require(type(value) is dict and set(value)=={'base_sha256','selection'} and value['base_sha256']==proof['base_sha256'],'TREE_FIELDS_OR_STALE_BASE')
    moves={};members=proof['eligible_members'];dest=proof['destinations']
    def visit(node,start,n,d):
        if d==0:require(node is None,'TREE_EMPTY_BRANCH');return
        if d==n:
            require(type(node) is list and len(node)==n and all(type(s) is str and s in dest for s in node),'TREE_FULL_BRANCH_DESTINATIONS')
            for h,s in zip(members[start:start+n],node):
                require(h not in moves,'TREE_DUPLICATE_MEMBER');moves[h]=s
            return
        require(type(node) is list and len(node)==3 and type(node[0]) is int,'TREE_SPLIT_FIELDS')
        a=n//2;b=n-a;j=node[0]
        require(max(0,d-b)<=j<=min(d,a),'TREE_EXACT_COUNT')
        visit(node[1],start,a,j);visit(node[2],start+a,b,d-j)
    visit(value['selection'],0,len(members),proof['required_departures'])
    require(len(moves)==proof['required_departures'],'TREE_DISTINCT_EXACT_DEPARTURES')
    result={'owners':{**base['owners'],**moves}}
    require(not validate_map(result,evidence,catalog),'TREE_FINAL_WHOLE_MAP_INVALID')
    return result

def request(e,c,base,proof):
    from .initializer import SYSTEM,RESERVE,loads
    from .staged import overview
    from .evidence import safe_text
    instructions=('ONE MECHANICAL CORRECTION. Return only {base_sha256,selection}. '
        'Select exactly required_departures distinct non-anchor donor members and legal destinations yourself from the evidence. '
        'No inbound, unchanged-owner or unrelated moves. Every unselected owner stays exactly as saved. '
        'This version uses a readable count tree over eligible_members in its displayed order. The root covers the entire list with count required_departures. '
        'For any range of n members and count d: if d=0 return null (select none); if d=n return an array of n allowed destination strings, one per member in range order (select all). '
        'Otherwise split the range into its first floor(n/2) members and remaining members and return [j,left,right]. '
        'Choose j, the count you select in the left range; recurse on left with j and right with d-j. '
        'Counts and positions convey no preference or responsibility; they only identify your choices. '
        'All legal subsets and destinations remain possible. This changes output presentation and sampling, not the repair domain. '
        'Use compact JSON; no prose. Anchors and correction restrictions end at P0 seal. No quality/metric feedback.\n')
    text,_=overview(e)
    prompt=instructions+'Language: '+REVISION+'\nProof and eligible order: '+raw(proof).decode()+\
        '\nAccepted model catalog: '+raw(c).decode()+'\nExact saved base: '+raw(loads(base,e,c)).decode()+\
        '\nHard constraints: '+raw(e['constraints']).decode()+'\n'+e['warning']+'\n'+text
    return dict(model='qwen2.5:14b',system=SYSTEM,prompt=safe_text(prompt),format=schema(proof),stream=False,truncate=False,shift=False,
        keep_alive='30m',options=dict(seed=1730,temperature=.2,num_ctx=32768,num_predict=RESERVE))
