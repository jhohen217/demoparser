"""Controlled legacy-format ablation of an observed extended Aim recipe.

Diagnostic only: removes precisely the 31 extended bits, retaining every
common task field and opaque suffix. It is not an animation repair.
"""
from .animtask_context_codec_2000943_v1 import decode, encode_fields


EXTRA = frozenset(('member8c.raw8', 'member90.raw8', 'member95.raw3',
                   'member96.raw5', 'member70.raw6', 'member94.raw1'))


def without_extension(topology, payload, context):
    if context['recipe_version'] != 65538:
        raise ValueError('Explicit low2/high1 source required')
    old = decode(topology, payload, context)
    aims = [t for t in old['tasks'] if t['type_id'] == 14]
    if len(aims) != 1:
        raise ValueError('Exactly one extended Aim task required')
    prefix = f"task{aims[0]['index']}.aim."
    removed = [f for f in old['payload']['fields']
               if f['name'].startswith(prefix) and f['name'][len(prefix):] in EXTRA]
    if len(removed) != 6 or sum(f['width'] for f in removed) != 31:
        raise ValueError('Exact 31-bit Aim extension required')
    names = {f['name'] for f in removed}
    fields, cursor = [], 0
    for field in old['payload']['fields']:
        if field['name'] in names:
            continue
        fields.append(dict(field, offset=cursor))
        cursor += field['width']
    before = old['payload']
    count = before['byte_count'] - 4
    tail_bits = count * 8 - cursor
    # Insertion reserves four bytes for 31 bits, leaving one zero padding bit.
    # Refuse rather than discard a live suffix bit when stripping that padding.
    if tail_bits < 0 or before['opaque_tail_raw'] >= 1 << tail_bits:
        raise ValueError('Extension padding is not removable without data loss')
    stream = dict(byte_count=count, fields=fields, consumed_bits=cursor,
                  opaque_tail_bits=tail_bits, opaque_tail_raw=before['opaque_tail_raw'])
    result = encode_fields(stream)
    target_context = dict(context, recipe_version=2)
    checked = decode(topology, result, target_context)
    if [(f['name'], f['width'], f['raw']) for f in checked['payload']['fields']] != [
            (f['name'], f['width'], f['raw']) for f in fields]:
        raise ValueError('Ablation changed a retained field')
    if checked['payload']['opaque_tail_raw'] != before['opaque_tail_raw']:
        raise ValueError('Ablation changed the opaque suffix')
    return dict(payload=result, context=target_context, removed_fields=removed,
                common_fields_preserved=True, opaque_suffix_preserved=True,
                diagnostic_only=True, conversion_qualified=False)
