import copy
import json
import struct
import unittest

from .window_resource_comparison_v1 import glb_signature
from .repair_window_precache_paths_current_v1 import registration_plan, verify_changed_frame
from .external_cs2_upgrader_v1 import wire


def fixture_glb(*, outside=False):
    raw,views,accessors,attributes = bytearray(),[],[],{}
    for name,width in [('POSITION',3),('NORMAL',3),('TANGENT',4),('TEXCOORD_0',2),('COLOR_0',4)]:
        values = struct.pack('<'+'f'*(4*width),*[float(i) for i in range(4*width)])
        attributes[name] = len(accessors)
        views.append(dict(buffer=0,byteOffset=len(raw),byteLength=len(values)))
        accessors.append(dict(bufferView=len(views)-1,componentType=5126,type='VEC'+str(width),count=4))
        raw.extend(values)
    values = struct.pack('<6I',0,1,2,0,2,3)
    views.append(dict(buffer=0,byteOffset=len(raw),byteLength=len(values)));raw.extend(values)
    accessors.append(dict(bufferView=len(views)-1,componentType=5125,type='SCALAR',count=6))
    if outside: accessors[0]['byteOffset'] = len(raw)
    doc=dict(asset=dict(version='2.0'),buffers=[dict(byteLength=len(raw))],bufferViews=views,accessors=accessors,
             meshes=[dict(primitives=[dict(attributes=attributes,indices=5)])],nodes=[dict(mesh=0)],scenes=[dict(nodes=[0])])
    encoded=json.dumps(doc).encode();encoded+=b' '*((-len(encoded))%4)
    return struct.pack('<III',0x46546c67,2,28+len(encoded)+len(raw))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(raw),0x004e4942)+raw


class WindowPrecacheTests(unittest.TestCase):
    def test_dense_geometry_is_read_but_accessor_escape_is_refused(self):
        signature=glb_signature(fixture_glb())
        self.assertEqual(signature['attributes']['INDICES']['hex'],'000000000100000002000000000000000200000003000000')
        with self.assertRaises(ValueError): glb_signature(fixture_glb(outside=True))

    def test_non_manifest_spawn_group_field_cannot_be_changed(self):
        before=(0,15,10,wire.encvar(8)+wire.encvar(1),b'')
        after=(0,15,10,wire.encvar(8)+wire.encvar(2),b'')
        with self.assertRaises(ValueError): verify_changed_frame(before,after)

    def test_alias_plan_requires_all_compared_assets_in_one_content_group(self):
        def name(i): return f'maps/de_nuke/entities/{i}_window_additive_{i}_2.vmdl_c'
        mapping={name(i):name(i+100) for i in range(8)}
        comparison=dict(schema='nuke-window-resource-content-comparison.v1',mapping=mapping,
            all_decoded_geometry_attributes_indices_transforms_equal=True,all_shared_model_mesh_reference_data_equal=True,
            models=[dict(role=role,path=p,geometry_sha256='A'*64,profile_sha256='B'*64)
                    for role,paths in [('historical',mapping),('current',mapping.values())] for p in paths])
        records=[dict(paths=[p.removesuffix('_c') for p in mapping],command=15,network_type=8)]
        self.assertEqual(len(registration_plan(records,comparison)[0]),8)
        invalid=copy.deepcopy(comparison);invalid['models'][0]['profile_sha256']='C'*64
        with self.assertRaises(ValueError): registration_plan(records,invalid)
        with self.assertRaises(ValueError): registration_plan([dict(records[0],paths=records[0]['paths'][:-1])],comparison)
        with self.assertRaises(ValueError): registration_plan([dict(records[0],command=7)],comparison)


if __name__ == '__main__': unittest.main()
