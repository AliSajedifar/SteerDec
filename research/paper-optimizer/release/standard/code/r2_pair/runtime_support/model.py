"""Provisioning HTTP only. Scientific dispatch uses the frozen R2 provider."""
import urllib.request,json
class TransportUnknown(Exception):pass
class Client:
    def __init__(self,base='http://127.0.0.1:11435',tokenizer=None):self.base=base;self.tokenizer=tokenizer
    def get(self,path):
        with urllib.request.urlopen(self.base+path,timeout=30) as r:return json.load(r)
    def post(self,path,value,timeout=900):
        data=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
        req=urllib.request.Request(self.base+path,data=data,headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=timeout) as r:return json.load(r)
