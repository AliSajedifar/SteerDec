"""Convenience seam for the four-project resource coordinator."""
from .uf6 import *
def r2_resources(client,model,vocabulary,root):
    return client,native_gate(model,ROOT/model.value['native']['converter'],vocabulary,root,focus_k=6)
