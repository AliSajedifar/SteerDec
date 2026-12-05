"""Retain exact manifest/CUDA/placement/preflight; adapt only stage budget accounting."""
from experiments.catalog_bound_keyed_v5.runtime import Resources as BaseResources, ProvisioningClient
from .native import Gate
from .model import Client as StageClient
from .profile import PROFILE
from .contract import identity

class Client(ProvisioningClient):
    complete=StageClient.complete

class Resources(BaseResources):
    def ensure(self):
        super().ensure()
        if not isinstance(self.client,Client):
            self.client.__class__=Client
            self.gate.__class__=Gate
            self.gate.identity=dict(self.gate.identity,hybrid_profile_identity=identity(PROFILE))
            self.runtime['hybrid_profile']=PROFILE
