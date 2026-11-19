import unittest
from .audit_source_ground_history_v1 import transitions,packet_domains


class GroundHistoryTests(unittest.TestCase):
    def test_single_pass_iterator_retains_compressed_full_checkpoints(self):
        frames=iter([(0,7,3840),(1,7,3841),(2,77,3841),(3,7,3842)])
        self.assertEqual(packet_domains(frames,3840,3842),([3840,3841,3842],{3841}))

    def test_observed_airborne_to_grounded_publication(self):
        points=[[2,100,1,16384,100,0],[3,101,0,16777215,100,0],[4,102,0,16777215,100,0],[5,103,1,16384,100,0]]
        result=transitions(points)
        self.assertEqual([e['kind']for e in result],['observed_takeoff','observed_landing'])
        self.assertEqual(result[1]['label'],5)
        self.assertEqual(result[1]['observed_airborne_server_ticks'],2)

    def test_initial_airborne_state_does_not_invent_takeoff(self):
        result=transitions([[2,100,0,16777215,100,0],[3,101,1,16384,100,0]])
        self.assertEqual(len(result),1)
        self.assertIsNone(result[0]['takeoff'])

    def test_death_respawn_and_health_changes_are_not_landing(self):
        for after in ([3,101,1,16384,0,1],[3,101,1,16384,100,0],[3,101,1,16384,90,0]):
            self.assertEqual(transitions([[2,100,0,16777215,81,0],after]),[])

    def test_other_flag_bits_do_not_make_ground_transitions(self):
        self.assertEqual(transitions([[2,100,1,16384,100,0],[3,101,257,16384,100,0]]),[])


if __name__=='__main__':unittest.main()
