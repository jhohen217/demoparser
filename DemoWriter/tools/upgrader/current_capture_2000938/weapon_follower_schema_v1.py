"""Isolated, prefix-preserving weapon-body schema extension.

Only caller-selected class body references change. Old shared body versions,
including those used by unrelated props, remain byte-exact.
"""
from tools import augment_ag2_schema as ag2
from tools.restore_probe import encvar
from . import destination_dockcase_v1 as io

NAMES = ('m_nAnimationAlgorithm','m_nSecondarySkeletonMasterCount')
BODYGROUPS = 'm_nBodyGroupChoices'
BODYGROUP_TYPE = 'CNetworkUtlVectorBase< int32 >'


def bodygroup_paths(flat, weapon_classes):
    """Find typed choices in each weapon's actual body serializer version."""
    symbols, _, descriptors, serializers = ag2.unpack(flat)
    result = {}
    for class_name in sorted(weapon_classes):
        _, weapon = serializers[class_name, 0]
        body_refs = [(index, descriptors[member])
                     for index, member in enumerate(v for t, _, v, _ in ag2.fields(weapon) if t == 3)
                     if ag2.name_of(descriptors[member], symbols) == 'CBodyComponent']
        io.require(len(body_refs) == 1, f'Expected one body reference for {class_name}')
        root, reference = body_refs[0]
        body_name = symbols[ag2.one(reference, 7)]
        io.require(body_name == ag2.TARGET, f'Unsupported weapon body serializer for {class_name}')
        version = next((v for t, _, v, _ in ag2.fields(reference) if t == 8), 0)
        _, body = serializers[body_name, version]
        choices = [(index, descriptors[member])
                   for index, member in enumerate(v for t, _, v, _ in ag2.fields(body) if t == 3)
                   if ag2.name_of(descriptors[member], symbols) == BODYGROUPS]
        if choices:
            io.require(len(choices) == 1 and symbols[ag2.one(choices[0][1], 1)] == BODYGROUP_TYPE,
                       f'Expected one signed-integer bodygroup vector for {class_name}')
            result[class_name] = [root, choices[0][0]]
    return result


def scalar(raw, tag, value):
    found = [x for x in ag2.fields(raw) if x[0] == tag]
    io.require(len(found) <= 1 and all(x[1] == 0 for x in found), 'Unique scalar descriptor member required')
    if found:
        return b''.join(encvar(tag*8)+encvar(value) if t == tag else original
                        for t,w,v,original in ag2.fields(raw))
    return raw+encvar(tag*8)+encvar(value)


def extend(flat, weapon_classes, *, names=NAMES):
    io.require(type(weapon_classes) is set and weapon_classes and
               all(isinstance(n,str) and n.startswith('C') for n in weapon_classes),
               'Explicit recorded weapon class set required')
    io.require(type(names) is tuple and names and len(set(names)) == len(names)
               and set(names) <= {*NAMES, BODYGROUPS}, 'Explicit supported weapon body fields required')
    symbols, serializers, descriptors, named = ag2.unpack(flat)
    old_index, old = named[ag2.TARGET,0]
    _, prototype = named[ag2.TARGET,4]
    old_fields = [v for t,w,v,r in ag2.fields(old) if t == 3]
    old_names = [ag2.name_of(descriptors[i],symbols) for i in old_fields]
    io.require(len(set(old_names)) == len(old_names) and not set(names)&set(old_names),
               'Old body must have a unique untouched prefix without the requested fields')
    available = {ag2.name_of(descriptors[v],symbols):v for t,w,v,r in ag2.fields(prototype) if t == 3}
    io.require(set(names) <= set(available), 'Exact current bound weapon body descriptors required')
    version = max(v for (n,v) in named if n == ag2.TARGET)+1
    new_body = scalar(old,2,version)+b''.join(encvar(24)+encvar(available[n]) for n in names)
    extra = []; replacements = {}; classes = {}; descriptor_cache = {}
    for cls in sorted(weapon_classes):
        index, raw = named[cls,0]
        fields = [v for t,w,v,r in ag2.fields(raw) if t == 3]
        roots = [i for i,d in enumerate(fields) if ag2.name_of(descriptors[d],symbols) == 'CBodyComponent']
        io.require(len(roots) == 1, 'Unique actual weapon body field required: '+cls)
        root = roots[0]; descriptor = fields[root]
        target = ag2.one(descriptors[descriptor],7)
        prior = next((v for t,w,v,r in ag2.fields(descriptors[descriptor]) if t == 8),0)
        io.require(symbols[target] == ag2.TARGET and prior == 0,
                   'Only exact old body@0 weapon references supported: '+cls)
        if descriptor not in descriptor_cache:
            descriptor_cache[descriptor] = len(descriptors)+len(extra)
            extra.append(scalar(descriptors[descriptor],8,version))
        changed = descriptor_cache[descriptor]
        ordinal = 0; updated = bytearray()
        for t,w,v,original in ag2.fields(raw):
            if t == 3:
                if ordinal == root: original = encvar(24)+encvar(changed)
                ordinal += 1
            updated += original
        replacements[index] = bytes(updated)
        classes[cls] = dict(body_root=root, original_descriptor=descriptor, new_descriptor=changed,
                            paths={n:[root,len(old_fields)+i] for i,n in enumerate(names)})
    first_weapon = min(replacements)
    io.require(old_index < first_weapon and len(descriptor_cache) == 1,
               'One shared old weapon body reference and a later first weapon required')
    # The legacy offline parser caches nested fields by name at their first
    # use, rather than resolving the descriptor's explicit version. Define the
    # new version at the old position, bind its unique weapon descriptor at
    # the first weapon, then restore the unchanged old definition before any
    # old descriptor is used. This remains a valid dependency ordering for
    # the native version-aware schema and preserves unrelated old bindings.
    for raw in serializers[old_index+1:first_weapon]:
        for t,w,index,original in ag2.fields(raw):
            if t != 3: continue
            reference = next((v for n,k,v,r in ag2.fields(descriptors[index]) if n == 7),None)
            io.require(reference is None or symbols[reference] != ag2.TARGET,
                       'An intervening serializer needs the old body; version-aware parser required')
    output = bytearray(); ordinal = 0
    for t,w,v,original in ag2.fields(flat):
        if t == 1:
            if ordinal == old_index:
                output += ag2.packed(1,new_body)
                ordinal += 1
                continue
            if ordinal in replacements: original = ag2.packed(1,replacements[ordinal])
            restore_old = ordinal == first_weapon
            ordinal += 1
        output += original
        if t == 1 and restore_old: output += ag2.packed(1,old)
    for descriptor in extra: output += ag2.packed(3,descriptor)
    result = bytes(output); sy,se,de,na = ag2.unpack(result)
    io.require(sy == symbols and de[:len(descriptors)] == descriptors and
               len(se) == len(serializers)+1 and (ag2.TARGET,version) in na,
               'Existing symbols/descriptors and exactly one new body version required')
    for key,(i,original) in named.items():
        io.require(na[key][1] == replacements.get(i,original), 'Unrelated serializer changed: '+str(key))
    new_fields = [v for t,w,v,r in ag2.fields(na[ag2.TARGET,version][1]) if t == 3]
    io.require(new_fields == old_fields+[available[n] for n in names], 'Old body field indices changed')
    return result, dict(new_body_version=version, old_body_fields=len(old_fields),
        added_fields=list(names), classes=classes, all_old_shared_body_serializers_byte_exact=True,
        all_nonweapon_serializers_byte_exact=True, all_existing_descriptors_byte_exact=True,
        old_definition_relocated_after_first_weapon=True,
        legacy_parser_first_use_binding_order_preserved=True)
