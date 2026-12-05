"""Reuse bounded diagnostics; reject escaped unpaired Unicode surrogates too."""
from experiments.initializer_repair.errors import Errors as OriginalErrors,fields,string,path,REVISION

class Errors(OriginalErrors):
    def decode(self,body):
        value=super().decode(body)
        def check(x):
            if type(x) is str:x.encode('utf-8','strict')
            elif type(x) is dict:
                for k,v in x.items():check(k);check(v)
            elif type(x) is list:
                for v in x:check(v)
        try:check(value)
        except (UnicodeError,RecursionError) as exc:
            self.items=[];self.skipped=[]
            self.add('STRICT_JSON','$','Finite UTF-8 JSON with valid Unicode scalar strings',str(exc))
            self.skip('structural_and_membership_checks',['Invalid Unicode or excessive nesting']);return None
        return value
