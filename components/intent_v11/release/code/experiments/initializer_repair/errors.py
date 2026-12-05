"""Stable bounded feedback; raw replies and complete diagnostic records survive."""
import json,re
from collections import Counter

REVISION='initializer-structured-errors-v1'
class Pairs(list):pass
def path(parent,key):return parent+'.'+key if re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',key) else parent+'['+json.dumps(key,ensure_ascii=False)+']'
def short(value):
    if isinstance(value,str) and len(value)>320:return dict(prefix=value[:320],characters=len(value),truncated=True)
    return value
def feedback_value(value):
    """Only the transmitted view is bounded; full diagnostics retain witnesses."""
    if isinstance(value,list):
        return [feedback_value(x) for x in value] if len(value)<=6 else dict(first=[feedback_value(x) for x in value[:6]],total_items=len(value),omitted_items=len(value)-6)
    if isinstance(value,dict):return {k:feedback_value(v) for k,v in value.items()}
    return short(value)
class Errors:
    def __init__(self):self.items=[];self.skipped=[]
    def add(self,code,where,expected,actual,**witness):self.items.append(dict(code=code,path=where,expected=expected,actual=short(actual),**witness))
    def skip(self,check,blockers):self.skipped.append(dict(status='NOT_CHECKED_DEPENDENCY',check=check,blockers=blockers))
    def decode(self,body):
        try:
            if isinstance(body,bytes):body=body.decode('utf-8','strict')
            if type(body) is not str:raise TypeError('Response must be UTF-8 text')
            if len(body.encode('utf-8','strict'))>65536:raise ValueError('REPLY_BYTE_BOUND: maximum 65536 UTF-8 bytes')
            value=json.loads(body,object_pairs_hook=Pairs,parse_constant=lambda s:(_ for _ in ()).throw(ValueError('NONFINITE_JSON:'+s)))
        except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
            self.add('STRICT_JSON','$','One UTF-8 finite JSON object, <=65536 bytes',str(exc));self.skip('structural_and_membership_checks',['STRICT_JSON']);return None
        def walk(v,p):
            if isinstance(v,Pairs):
                out={}
                for k,x in v:
                    pp=path(p,k)
                    if k in out:self.add('DUPLICATE_OBJECT_KEY',pp,'Exactly one occurrence',k)
                    out[k]=walk(x,pp)
                return out
            if isinstance(v,list):return [walk(x,p+'['+str(i)+']') for i,x in enumerate(v)]
            return v
        try:return walk(value,'$')
        except RecursionError:self.add('JSON_NESTING','$','Bounded navigable JSON','Recursion limit');return None
    def feedback(self,max_items=12,max_bytes=7000):
        """First representative of every category before additional occurrences."""
        groups={}
        for e in self.items:groups.setdefault(e['code'],[]).append(e)
        order=[g[0] for g in groups.values()]+[e for g in groups.values() for e in g[1:]]
        selected=[]
        for e in order:
            if len(selected)>=max_items:break
            view=feedback_value(e)
            if len(json.dumps(selected+[view],ensure_ascii=False).encode())>max_bytes-1500:continue
            selected.append(view)
        total=Counter(e['code'] for e in self.items);sent=Counter(e['code'] for e in selected)
        return dict(revision=REVISION,total=len(self.items),shown=len(selected),omitted=len(self.items)-len(selected),
            category_counts=dict(total),omitted_by_code={k:v-sent[k] for k,v in total.items() if v>sent[k]},errors=selected,
            not_checked=self.skipped[:8],not_checked_total=len(self.skipped))
    def result(self,response=None,**facts):
        return dict(status='CONTRACT_FAILURE',mechanically_valid=False,repairable=True,response=response,reason='Structured mechanical errors',
            error_revision=REVISION,errors=self.items,not_checked=self.skipped,feedback=self.feedback(),**facts)

def fields(v,names,p,e,code='FIELDS'):
    if type(v) is not dict:e.add('TYPE',p,'object',type(v).__name__);return False
    ok=True
    for k in names:
        if k not in v:e.add(code,path(p,k),'required applicable field','MISSING');ok=False
    for k in v:
        if k not in names:e.add(code,path(p,k),'field absent in this action/structure',v[k]);ok=False
    return ok
def string(v,p,e,maximum,nonempty=True):
    good=type(v) is str and len(v)<=maximum and (not nonempty or bool(v.strip()))
    if not good:e.add('STRING',p,dict(type='string',maximum_characters=maximum,nonblank=nonempty),v)
    return good
