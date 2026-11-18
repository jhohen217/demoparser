import copy
import unittest
from unittest.mock import patch
from .readonly_clocked_pose_2000946_v1 import annotated,ClockedReader,OwnedReader


def actor():
    clock=dict(pointer=123,frame_candidate=10,tick_candidate=20,time_candidate=.3125)
    return dict(raw_clock=clock,after_clock=dict(clock),graph_fields={'m_nAnimationAlgorithm':2},pawn={'records':[[1,2,3]]})


class ClockedPoseTests(unittest.TestCase):
    def test_annotation_retains_original_values_without_mutating_native_fields(self):
        source=actor();before=copy.deepcopy(source);result=annotated(source)
        self.assertEqual(source,before);self.assertEqual(result['pawn'],source['pawn'])
        self.assertEqual(result['graph_fields']['m_nAnimationAlgorithm'],2)
        info=result['graph_fields']['_observation_clock']
        self.assertFalse(info['native_graph_member']);self.assertFalse(info['bone_evaluation_timestamp_qualified'])
        info['before']['time_candidate']=0
        self.assertEqual(source,before)

    def test_every_clock_crossing_and_nonfinite_timestamp_refuses(self):
        for field in ('pointer','frame_candidate','tick_candidate','time_candidate'):
            source=actor();source['after_clock'][field]+=1
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'changed across paired reads'):annotated(source)
        source=actor();source['raw_clock']['time_candidate']=source['after_clock']['time_candidate']=float('inf')
        with self.assertRaisesRegex(ValueError,'Finite'):annotated(source)

    def test_native_member_collision_is_not_overwritten(self):
        source=actor();source['graph_fields']['_observation_clock']={}
        with self.assertRaisesRegex(ValueError,'collision'):annotated(source)

    def test_parent_single_snapshot_stays_unannotated_until_paired_actor_returns(self):
        sample=actor();raw=dict(graph_fields=dict(sample['graph_fields']),pawn=sample['pawn'])
        reader=ClockedReader.__new__(ClockedReader)
        with patch.object(OwnedReader,'actor_once',return_value=raw),patch.object(ClockedReader,'clock',return_value=sample['raw_clock']):
            self.assertEqual(reader.actor_once(1,1),raw)
            result=reader.actor(1,1)
        self.assertTrue(result['two_pass_equal'])
        self.assertEqual(result['graph_fields']['_observation_clock']['before'],sample['raw_clock'])


if __name__=='__main__':unittest.main()
