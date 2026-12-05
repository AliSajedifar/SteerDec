"""Small origin-aware accessors; external source data never impersonates Maker."""
def type_axis(auth):
    return auth['type_order'] if auth.get('origin') == 'EXTERNAL_PARTITION_INPUT' else auth['b']['type_order']


def original_partition(auth):
    if auth.get('origin') == 'EXTERNAL_PARTITION_INPUT':
        return auth['partition_configuration'], auth['partition_assignment']
    return auth['h']['configuration'], auth['h']['assignment']


def root_field(parent):
    return 'external_root' if parent.get('root_kind') == 'EXTERNAL_PARTITION_INPUT' else 'original_maker'


def root_path(parent):
    return parent['root_manifest'] if parent.get('root_kind') == 'EXTERNAL_PARTITION_INPUT' else parent['maker_manifest']
