import unittest
from unittest.mock import patch

from . import readonly_scene_binding_census_2000948_v1 as census
from .readonly_pose_2000947_v1 import ModuleInfo as ResourceModuleInfo
from .readonly_pose_2000948_v1 import ModuleInfo


class SceneCensusPort(unittest.TestCase):
    def test_inventory_invokes_the_ported_full_census(self):
        reader = object.__new__(census.CensusReader)
        with patch.object(census.OwnedReader, 'owned_model_inventory', return_value={'rows': []}), \
             patch.object(reader, 'scene_census', return_value={'models': [{'model_name': 'example.vmdl'}]}) as observed:
            self.assertEqual(reader.owned_model_inventory([]), {
                'rows': [],
                'all_scene_binding_census': {'models': [{'model_name': 'example.vmdl'}]},
            })
        observed.assert_called_once_with()

    def test_census_uses_current_resource_and_owner_witnesses(self):
        scope = census._scene_census.__globals__
        self.assertIs(scope['resource_system'], census._resource_system)
        self.assertIs(scope['object_rtti'], census.object_rtti)
        self.assertIs(scope['scene_owner'], census.scene_owner)
        self.assertEqual(scope['CHUNKS'], census.CHUNKS)
        self.assertEqual(census._resource_system.__globals__['PROFILE'], census.PROFILE)

    def test_resource_enumerator_and_reader_share_the_ctypes_structure(self):
        self.assertIs(ModuleInfo, ResourceModuleInfo)
