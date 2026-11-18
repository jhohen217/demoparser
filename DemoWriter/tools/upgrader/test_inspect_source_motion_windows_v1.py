import unittest
from .inspect_source_motion_windows_v1 import window_labels,motion_rows


class SourceMotionWindowTests(unittest.TestCase):
    def test_packet_gap_remains_explicit_and_uses_original_predecessor(self):
        self.assertEqual(window_labels([2,4,7,8],4,8),[2,4,7,8])
        for first,last in ((2,8),(3,8),(4,9),(8,4),(4,300)):
            with self.assertRaises(ValueError):window_labels([2,4,7,8],first,last)

    def test_real_switch_and_clock_gap_are_preserved_without_interpolation(self):
        def state(t,handle,item):return dict(tick=t,handle=handle,pawn=dict(m_hActiveWeapon=handle,m_iHealth=100),weapon=dict(m_iItemDefinitionIndex=item,m_nSubclassID=item))
        base=dict(m_angEyeAngles=[0,0,0],m_angRotation=[0,0,0],m_fFlags=1,m_iHealth=100,
            m_cellX=32,m_cellY=32,m_cellZ=32,m_vecX=0.,m_vecY=0.,m_vecZ=0.)
        motion={2:base,4:dict(base,m_vecX=4.),7:dict(base,m_vecX=10.)}
        signals={2:state(2,100,42),4:state(4,100,42),7:state(7,200,7)}
        result=motion_rows(dict(pawn=95),[2,4,7],motion,{2:100,4:102,7:105},signals)
        self.assertEqual(result['missing_packet_labels'],[5,6])
        self.assertEqual([r['weapon_changed']for r in result['rows']],[False,True])
        self.assertEqual([r['source_kinematics']['planar_step_per_server_tick']for r in result['rows']],[2.,2.])
        self.assertEqual([r['item']for r in result['rows']],[42,7])
        with self.assertRaises(ValueError):motion_rows({},[2,4,7],motion,{2:100,4:100,7:105},signals)
        signals[4]['pawn']['m_iHealth']=99
        with self.assertRaises(ValueError):motion_rows({},[2,4,7],motion,{2:100,4:102,7:105},signals)


if __name__=='__main__':unittest.main()
