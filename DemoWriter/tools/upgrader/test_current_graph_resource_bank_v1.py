import unittest

from .current_graph_resource_bank_v1 import compiled_name


class CurrentGraphResourceBankTests(unittest.TestCase):
    def test_variant_resource_keeps_exact_vpk_name(self):
        name='animation/graphs/viewmodel/viewmodel_gun.vnmgraph+ak47.vnmgraph'
        self.assertEqual(compiled_name(name),name+'_c')
        self.assertEqual(compiled_name(name+'_c'),name+'_c')

    def test_traversal_other_asset_types_and_ambiguous_names_are_rejected(self):
        for name in ('animation/../outside.vnmclip','animation//outside.vnmclip',
            'Animation/a.vnmclip','animation/a.vmdl','C:/animation/a.vnmgraph',
            'animation/a.vnmclip\n','animation/a.vnmclip?x','animation/a\\b.vnmclip'):
            with self.subTest(name=name),self.assertRaises(ValueError):compiled_name(name)


if __name__=='__main__':unittest.main()
