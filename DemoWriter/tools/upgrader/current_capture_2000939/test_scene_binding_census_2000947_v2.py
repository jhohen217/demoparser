import unittest

from . import test_scene_binding_census_2000947_v1 as fixtures
from .readonly_scene_binding_census_2000947_v2 import admit_plain_scene


class PointSceneCensusTests(unittest.TestCase):
    def fixture(self,displacement=0):
        memory,witness=fixtures.SceneBindingCensusTests().hierarchy(displacement)
        memory.put(0x410,b'.?AVCGameSceneNode@@\0')
        witness['type_name']='.?AVNetworkVar_m_sceneNode@CBodyComponentPoint@@'
        return memory,witness

    def test_point_node_requires_an_actual_primary_scene_base(self):
        memory,witness=self.fixture()
        admit_plain_scene(memory,0,witness)
        self.assertEqual(len(memory._census_plain_scene_profiles),1)
        memory,witness=self.fixture(displacement=16)
        with self.assertRaises(ValueError):admit_plain_scene(memory,0,witness)

    def test_unknown_and_skeleton_nodes_are_not_accepted_as_plain_nodes(self):
        for name in ('.?AVUnrecognizedScene@@','.?AVCSkeletonInstance@@'):
            memory,witness=self.fixture();witness['type_name']=name
            with self.assertRaises(ValueError):admit_plain_scene(memory,0,witness)


if __name__=='__main__':unittest.main()
