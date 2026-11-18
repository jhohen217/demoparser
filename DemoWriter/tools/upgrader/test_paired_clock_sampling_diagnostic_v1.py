import unittest
from .paired_clock_sampling_diagnostic_v1 import describe_pair


def row(label,time,frame):
    clock=dict(pointer=100,frame_candidate=frame,tick_candidate=label,time_candidate=time)
    return dict(demo_label=label,client_frame=frame,elapsed_wall_seconds=time*4,
        graph_fields=dict(_observation_clock=dict(schema='paired-observation-global-clock.2000946.v1',before=clock,
            after=dict(clock),native_graph_member=False,bone_evaluation_timestamp_qualified=False)),
        label_boundary=dict(previous_demo_label=label-1,demo_label=label,world_root_step=4,
            root_relative_max_bone_step=8,root_relative_max_angle_degrees=10,root_relative_max_joint_step=2,
            root_relative_max_joint_angle_degrees=5,root_relative_max_bone='eye_target'))


class PairDiagnosticTests(unittest.TestCase):
    def test_adjacent_labels_do_not_imply_a_fixed_elapsed_time(self):
        a=row(10,1,100);b=row(11,1.02,106);result=describe_pair(a,b)
        self.assertEqual(result['label_delta'],1)
        self.assertAlmostEqual(result['native_global_time_delta_seconds'],.02)
        self.assertEqual(result['native_frame_delta'],6)
        self.assertEqual(result['raw_metrics']['root_relative_max_bone_step'],8)
        self.assertFalse(result['normalized_seam_gate_produced'])

    def test_zero_or_replaced_global_clock_stays_an_explicit_diagnostic_refusal(self):
        a=row(10,1,100);b=row(11,1,101);result=describe_pair(a,b)
        self.assertFalse(result['clock_interval_usable'])
        self.assertIn('nonpositive_global_time_delta',result['clock_interval_refusals'])
        b=row(11,1.02,101)
        for key in ('before','after'):b['graph_fields']['_observation_clock'][key]['pointer']=200
        self.assertIn('global_clock_pointer_changed',describe_pair(a,b)['clock_interval_refusals'])

    def test_unpaired_clocks_wrong_frames_or_mislabelled_pairs_cannot_be_analyzed(self):
        for change in ('clock','frame','label'):
            a=row(10,1,100);b=row(11,1.02,101)
            if change=='clock':b['graph_fields']['_observation_clock']['after']['time_candidate']+=1
            elif change=='frame':b['client_frame']+=1
            else:b['label_boundary']['previous_demo_label']=9
            with self.subTest(change=change),self.assertRaises(ValueError):describe_pair(a,b)


if __name__=='__main__':unittest.main()
