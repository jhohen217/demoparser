import ast
from pathlib import Path
import unittest

from .paired_clock_sampling_diagnostic_2000947_v1 import clock


class ClockFormatPortTests(unittest.TestCase):
    def test_both_declared_layout_tags_keep_the_same_values(self):
        expected=dict(pointer=123,frame_candidate=4,tick_candidate=5,time_candidate=1.)
        for build in ('2000946','2000947'):
            row=dict(graph_fields=dict(_observation_clock=dict(schema='paired-observation-global-clock.'+build+'.v1',
                native_graph_member=False,bone_evaluation_timestamp_qualified=False,before=expected,after=dict(expected))))
            self.assertEqual(clock(row),expected)

    def test_unpaired_current_clock_is_refused(self):
        row=dict(graph_fields=dict(_observation_clock=dict(schema='paired-observation-global-clock.2000947.v1',
            native_graph_member=False,bone_evaluation_timestamp_qualified=False,before=dict(time_candidate=1.),after=dict(time_candidate=2.))))
        with self.assertRaises(ValueError):clock(row)

    def test_unknown_format_is_not_normalized(self):
        with self.assertRaises(ValueError):clock(dict(graph_fields=dict(_observation_clock=dict(schema='unknown'))))

    def test_rate_formulas_and_numeric_calibration_are_unchanged(self):
        root=Path(__file__).parent
        for old,new,names in [('observer_time_seam_metrics_v1.py','observer_time_seam_metrics_v2.py',{'measure','float32_ulp'}),
            ('calibrate_component_observer_seams_v5.py','calibrate_component_observer_seams_v6.py',{'calibrate'}),
            ('compare_component_observer_seams_v5.py','compare_component_observer_seams_v6.py',{'classify','focus_gate'})]:
            a,b=[ast.parse((root/name).read_text(encoding='utf8'))for name in (old,new)]
            for name in names:
                before=next(n for n in a.body if isinstance(n,ast.FunctionDef)and n.name==name)
                after=next(n for n in b.body if isinstance(n,ast.FunctionDef)and n.name==name)
                self.assertEqual(ast.dump(before),ast.dump(after))


if __name__=='__main__':
    unittest.main()
