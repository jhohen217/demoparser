import copy
import unittest
from .task_resource_index_map_v2 import ResourceIndexMap


def fixture():
    return dict(schema='task-resource-index-map.2000943.v1',graph_resource_id_hex='0000000000000004',
        contexts={'2':dict(resource_count=3,resource_index_bits=2,mask_count=1,mask_index_bits=1),
                  '65539':dict(resource_count=2,resource_index_bits=2,mask_count=1,mask_index_bits=1)},
        resources=[dict(name='animation/anims/a.vnmclip_c',resource_id_hex='0000000000000001',indices={'2':0,'65539':1}),
                   dict(name='animation/anims/legacy_only.vnmclip_c',resource_id_hex='0000000000000002',indices={'2':1}),
                   dict(name='animation/graphs/b.vnmgraph_c',resource_id_hex='0000000000000003',indices={'2':2,'65539':0})])


class IndexMapTests(unittest.TestCase):
    def test_current_family_keeps_complete_index_guards(self):
        value=fixture()
        for build in ('2000945','2000946','2000947'):
            value['schema']=f'task-resource-index-map.{build}.v1'
            self.assertEqual(ResourceIndexMap(value).translate_sample(0,2,65539),1)
        value['schema']='task-resource-index-map.unobserved.v1'
        with self.assertRaisesRegex(ValueError,'index map required'):ResourceIndexMap(value)

    def test_translates_by_exact_clip_identity_and_context(self):
        m=ResourceIndexMap(fixture())
        self.assertEqual(m.translate_sample(0,2,65539),1)
        self.assertEqual(m.translate_sample(1,65539,2),0)
        self.assertEqual(m.clip_index('animation/anims/a.vnmclip',65539),1)
        c=dict(m.context(2),recipe_version=2,graph_resource_id_hex='0000000000000004')
        m.require_context(c)
        c['resource_count']=2
        with self.assertRaisesRegex(ValueError,'differs'):m.require_context(c)

    def test_missing_counterpart_graph_or_unknown_version_refuses(self):
        m=ResourceIndexMap(fixture())
        with self.assertRaisesRegex(ValueError,'unavailable'):m.translate_sample(1,2,65539)
        with self.assertRaisesRegex(ValueError,'not a graph'):m.translate_sample(2,2,65539)
        with self.assertRaisesRegex(ValueError,'Unobserved'):m.clip_index('animation/anims/a.vnmclip',65538)
        with self.assertRaisesRegex(ValueError,'outside'):m.resource_name(3,2)

    def test_duplicate_identity_index_name_or_missing_slot_refuses(self):
        for change in('id','index','name','slot'):
            d=fixture()
            if change=='id':d['resources'][1]['resource_id_hex']=d['resources'][0]['resource_id_hex']
            elif change=='index':d['resources'][1]['indices']['2']=0
            elif change=='name':d['resources'][1]['name']=d['resources'][0]['name']
            else:d['resources'].pop(1)
            with self.subTest(change=change),self.assertRaises(ValueError):ResourceIndexMap(d)

    def test_range_width_and_graph_guard_are_mandatory(self):
        d=fixture();d['contexts']['2']['resource_index_bits']=1
        with self.assertRaisesRegex(ValueError,'bounded'):ResourceIndexMap(d)
        m=ResourceIndexMap(fixture());c=dict(m.context(2),recipe_version=2)
        with self.assertRaisesRegex(ValueError,'differs'):m.require_context(c)


if __name__=='__main__':unittest.main()
