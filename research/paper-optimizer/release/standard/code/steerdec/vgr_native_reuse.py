"""Prospective distinct-focus capability; always qualify the actual pinned runtime."""
def qualified_gate(converter, vocabulary, output, recorded):
    from va.request_contract import enabled
    if enabled():
        from .direct_handle_focus import NativeGate
        return NativeGate(converter,vocabulary,output)
    from .distinct_focus import NativeGate
    return NativeGate(converter,vocabulary,output)
