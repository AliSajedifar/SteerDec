"""Only a known terminated owned process is classified here."""
class OwnedProcessTerminated(ConnectionError):
    def __init__(self,pid,returncode):
        super().__init__('OWNED_RUNTIME_PROCESS_TERMINATED: pid='+str(pid)+' returncode='+str(returncode))
        self.pid=pid;self.returncode=returncode

class PlacedClient:
    def __init__(self,resources,client):self.resources=resources;self.client=client
    def __getattr__(self,key):return getattr(self.client,key)
    def complete(self,*args,**kwargs):
        self.resources.verify_loaded()
        result=self.client.complete(*args,**kwargs)
        try:self.resources.verify_loaded()
        except OwnedProcessTerminated as exc:
            # Preserve a returned completion even though the post-check failed.
            exc.completion=result
            raise
        return result
