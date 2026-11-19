import unittest

from .repair_weapon_precache_paths_current_v1 import registration_plan


class WeaponPrecachePlanTests(unittest.TestCase):
    def setUp(self):
        self.mapping = {'phase2/weapons/models/ak47/weapon_rif_ak47_ag2.vmdl_c':
                        'weapons/models/ak47/weapon_rif_ak47.vmdl_c'}
        self.records = [dict(paths=['phase2/weapons/models/ak47/weapon_rif_ak47_ag2.vmdl'],
                             manifest_sha256='A'*64,command=8)]

    def test_current_counterpart_is_selected_without_removing_an_entry(self):
        mapping,sha,selected=registration_plan(self.records,self.mapping)
        self.assertEqual(next(iter(mapping.values())),'weapons/models/ak47/weapon_rif_ak47.vmdl')
        self.assertEqual(sha,'A'*64)
        self.assertEqual(selected,self.records)

    def test_unrelated_weapon_or_non_signon_context_is_refused(self):
        invalid={next(iter(self.mapping)):'weapons/models/awp/weapon_snip_awp.vmdl_c'}
        with self.assertRaises(ValueError):registration_plan(self.records,invalid)
        with self.assertRaises(ValueError):registration_plan([dict(self.records[0],command=15)],self.mapping)

    def test_partial_or_differently_pinned_occurrences_are_refused(self):
        mapping=dict(self.mapping)
        mapping['phase2/weapons/models/awp/weapon_snip_awp_ag2.vmdl_c']='weapons/models/awp/weapon_snip_awp.vmdl_c'
        with self.assertRaises(ValueError):registration_plan(self.records,mapping)
        with self.assertRaises(ValueError):registration_plan(self.records+[dict(self.records[0],manifest_sha256='B'*64)],self.mapping)


if __name__ == '__main__':
    unittest.main()
