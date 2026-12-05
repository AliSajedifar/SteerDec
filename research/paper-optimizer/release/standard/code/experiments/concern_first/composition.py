"""Future concern-composition bookkeeping only; no catalog generator."""
from collections import Counter

def validate_concern_partition(inventory, grouping):
    """Validate explicit accounting, including unresolved/absorbed concerns.

    inventory: [{concern_id, status: DECLARED|UNRESOLVED}]
    grouping: [{group_id, concerns: [{concern_id, disposition:
      REPRESENTED|ABSORBED|UNRESOLVED, reason?, acknowledges_unresolved?}]}]
    An unresolved concern may be represented or absorbed only when its
    uncertainty is explicitly acknowledged. No semantic entailment is claimed.
    """
    errors=[]
    ids=[x['concern_id'] for x in inventory]
    groups=[x['group_id'] for x in grouping]
    for name,values in [('inventory',ids),('group',groups)]:
        for value,count in Counter(values).items():
            if count!=1:errors.append(dict(code='DUPLICATE_'+name.upper()+'_ID',id=value,count=count))
    known={x['concern_id']:x for x in inventory}
    for x in inventory:
        if x.get('status') not in ('DECLARED','UNRESOLVED'):
            errors.append(dict(code='INVALID_INVENTORY_STATUS',id=x['concern_id']))
    counts=Counter()
    for group in grouping:
        for entry in group['concerns']:
            cid=entry['concern_id'];counts[cid]+=1
            if cid not in known:
                errors.append(dict(code='UNKNOWN_CONCERN',id=cid,group_id=group['group_id']));continue
            disposition=entry.get('disposition')
            if disposition not in ('REPRESENTED','ABSORBED','UNRESOLVED'):
                errors.append(dict(code='INVALID_DISPOSITION',id=cid))
            if disposition in ('ABSORBED','UNRESOLVED') and not str(entry.get('reason','')).strip():
                errors.append(dict(code='MISSING_EXPLANATION',id=cid))
            if known[cid]['status']=='UNRESOLVED' and disposition!='UNRESOLVED' and entry.get('acknowledges_unresolved') is not True:
                errors.append(dict(code='SILENTLY_RESOLVED',id=cid))
    for cid in ids:
        if counts[cid]!=1:errors.append(dict(code='MISSING_CONCERN' if counts[cid]==0 else 'DUPLICATED_CONCERN',id=cid,count=counts[cid]))
    return dict(valid=not errors,errors=errors,declared_count=len(ids),accounted_count=sum(counts[c]==1 for c in ids),
                scope='bookkeeping only; neither semantic completeness nor architecture validation')

def fixtures():
    inv=[dict(concern_id='amber',status='DECLARED'),dict(concern_id='teal',status='UNRESOLVED')]
    def group(entries):return [dict(group_id='group-a',concerns=entries)]
    a=dict(concern_id='amber',disposition='REPRESENTED')
    t=dict(concern_id='teal',disposition='UNRESOLVED',reason='Responsibility not established')
    cases={
        'valid':(inv,group([a,t]),True),
        'missing':(inv,group([a]),False),
        'duplicate':(inv,group([a,a,t]),False),
        'unresolved_silently_resolved':(inv,group([a,dict(concern_id='teal',disposition='REPRESENTED')]),False),
        'unknown':(inv,group([a,t,dict(concern_id='violet',disposition='REPRESENTED')]),False),
        'explicit_absorption':(inv,group([a,dict(concern_id='teal',disposition='ABSORBED',reason='Included pending interpretation',acknowledges_unresolved=True)]),True),
        'absorption_without_reason':(inv,group([dict(concern_id='amber',disposition='ABSORBED'),t]),False),
        'duplicate_inventory':(inv+inv[:1],group([a,t]),False),
        'duplicate_group':(inv,group([a])+group([t]),False),
    }
    out=[]
    for name,(inventory,grouping,expected) in cases.items():
        result=validate_concern_partition(inventory,grouping)
        assert result['valid']==expected,(name,result)
        out.append(dict(name=name,inventory=inventory,grouping=grouping,expected_valid=expected,result=result))
    return out
