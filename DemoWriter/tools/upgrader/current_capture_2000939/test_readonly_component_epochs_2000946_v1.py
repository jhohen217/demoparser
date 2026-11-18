import copy
import struct
import unittest
from .readonly_component_epochs_2000946_v1 import numeric_views,annotated
from .capture_readonly_pose_stream_2000946_v1 import retryable_pose_error


class ComponentEpochTests(unittest.TestCase):
    def test_raw_bits_and_nonfinite_alternative_views_are_retained_without_type_claim(self):
        value=numeric_views(struct.pack('<i',-1))
        self.assertEqual(value['raw_hex'],'ffffffff');self.assertEqual(value['i32_candidate'],-1)
        self.assertFalse(value['f32_finite']);self.assertIsNone(value['f32_candidate'])
        self.assertFalse(value['native_type_interpretation_qualified'])
        self.assertEqual(numeric_views(struct.pack('<f',1.25))['f32_candidate'],1.25)
        with self.assertRaises(ValueError):numeric_views(b'123')

    def test_component_changes_and_clock_crossings_refuse_without_mutating_actor(self):
        clock=dict(pointer=1,frame_candidate=2,tick_candidate=3,time_candidate=.5)
        actor=dict(raw_clock=clock,graph_fields={'m_nAnimationAlgorithm':2});original=copy.deepcopy(actor)
        fields={'pawn':{'m_nSimulationTick':numeric_views(struct.pack('<i',3))}}
        result=annotated(actor,fields,copy.deepcopy(fields),clock)
        self.assertEqual(actor,original);self.assertFalse(result['graph_fields']['_component_epoch_candidates']['bone_evaluation_timestamp_qualified'])
        for after,end in [({},clock),(fields,dict(clock,frame_candidate=4))]:
            with self.assertRaises(ValueError)as error:annotated(actor,fields,after,end)
            self.assertTrue(retryable_pose_error(error.exception))


if __name__=='__main__':unittest.main()
