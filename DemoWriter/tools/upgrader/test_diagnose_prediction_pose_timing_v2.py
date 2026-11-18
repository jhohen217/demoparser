import math
import unittest

from .diagnose_prediction_pose_timing_v2 import chord,scores


class PredictionTimingDiagnosticTests(unittest.TestCase):
    def test_geometric_chord(self):
        self.assertAlmostEqual(chord(dict(yaw=0,pitch=0),dict(yaw=90,pitch=0),1000),math.sqrt(2)*1000)

    def test_fixed_lags_use_identical_source_coverage_and_preserve_counts(self):
        inputs={t:dict(yaw=20 if t in(4,5,8)else 0,pitch=0)for t in range(13)}
        rows=[dict(demo_label=t,previous_demo_label=t-1,root_relative_max_bone='eye_target',
                   root_relative_max_bone_step=chord(inputs[t-2],inputs[t-1],1000))for t in range(5,10)]
        rows+=[dict(demo_label=20,previous_demo_label=19,root_relative_max_bone='eye_target',root_relative_max_bone_step=0),
               dict(demo_label=21,previous_demo_label=20,root_relative_max_bone='hand_R',root_relative_max_bone_step=0),
               dict(demo_label=21,previous_demo_label=21)]
        rows=[dict(demo_label=r['demo_label'],label_boundary=r,root_relative_max_bone_step=-9999)if r.get('previous_demo_label')!=r['demo_label']else dict(demo_label=r['demo_label'])for r in rows]
        result=scores(rows,inputs,1000)
        self.assertEqual({v['pairs']for v in result['scores'].values()},{5})
        self.assertEqual(result['scores']['1']['mean_absolute_error'],0)
        self.assertGreater(result['scores']['0']['mean_absolute_error'],0)
        self.assertEqual((result['boundary_pairs'],result['unavailable_common_source_pairs'],
                          result['other_maximum_bone_pairs'],result['rows_without_boundary_metrics']),(7,1,1,1))
