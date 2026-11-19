import math
import unittest
from .source_motion_estimate_v1 import estimate


def sample(x,y=0.,*,eye=0.,friction=1.):
    row=dict(m_angEyeAngles=[0.,eye,0.],m_flFriction=friction,m_fFlags=1)
    for axis,value in zip('XYZ',(x,y,0.)):
        cell=math.floor((value+16384)/512);row['m_cell'+axis]=cell;row['m_vec'+axis]=value-(cell*512-16384)
    return row


class MotionEstimateContracts(unittest.TestCase):
    def test_quadratic_motion_has_known_center_velocity_and_acceleration(self):
        # x(t)=64*t+256*t*t. The five exact binary-spaced observations
        # describe center velocity64and acceleration512 independently.
        values=[sample(64*(k/64)+256*(k/64)**2)for k in range(-2,3)]
        result=estimate(values,body_yaw=0.,friction=0.,stop_speed=0.,intent_deadzone=128.)
        self.assertAlmostEqual(result['estimated_world_velocity'][0],64.,places=4)
        self.assertAlmostEqual(result['estimated_world_acceleration'][0],512.,places=3)
        self.assertEqual(result['intent'],[1.,0.,0.]);self.assertFalse(result['physical_velocity_exact'])

    def test_stationary_data_stays_zero_and_view_body_frames_are_distinct(self):
        rest=estimate([sample(100.)for _ in range(5)],body_yaw=0.,friction=5.2,stop_speed=80.,intent_deadzone=128.)
        self.assertEqual(rest['intent'],[0.,0.,0.]);self.assertEqual(rest['horizontal_speed'],0.)
        moving=estimate([sample(float(k),eye=0.)for k in range(-2,3)],body_yaw=90.,friction=5.2,stop_speed=80.,intent_deadzone=128.)
        self.assertAlmostEqual(moving['velocity_direction'][1],-1.,places=6)
        self.assertEqual(moving['intent'],[1.,0.,0.])

    def test_stencil_and_teleport_domains_are_explicit(self):
        with self.assertRaises(ValueError):estimate([sample(0.)]*4,body_yaw=0.,friction=5.2,stop_speed=80.,intent_deadzone=128.)
        with self.assertRaises(ValueError):estimate([sample(x)for x in [0.,0.,2000.,2000.,2000.]],body_yaw=0.,friction=5.2,stop_speed=80.,intent_deadzone=128.)


if __name__=='__main__':unittest.main()
