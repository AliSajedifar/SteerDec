"""Prospective distinct-focus capability; always qualify the actual pinned runtime."""
def qualified_gate(converter, vocabulary, output, recorded):
    from .distinct_focus import NativeGate
    return NativeGate(converter,vocabulary,output)
