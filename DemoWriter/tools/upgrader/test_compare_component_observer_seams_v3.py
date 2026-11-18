import unittest
from .compare_component_observer_seams_v3 import classify,focus_gate


class TimeComparisonTests(unittest.TestCase):
    def test_missing_pair_or_uncovered_critical_pair_cannot_be_hidden_by_other_passes(self):
        rows=[dict(previous_demo_label=i-1,demo_label=i,classification='within_observer_time_envelope')for i in range(625,657)]
        self.assertTrue(focus_gate(rows,[[625,656]],[[634,635]])['passed'])
        rows=[r for r in rows if r['demo_label']!=641]
        self.assertFalse(focus_gate(rows,[[625,656]],[[634,635]])['passed'])
        rows[0]['classification']='uncovered_reference_group'
        self.assertFalse(focus_gate(rows,[[625,656]])['passed'])

    def test_every_metric_family_is_tested_and_exclusion_does_not_pass(self):
        row=dict(exclusion=None,group='g',observer_time=dict(observer_time_metrics={'all_bones':2,'all_angles':1}))
        groups={'g':dict(covered=True,metric_limits={'all_bones':{'limit':1},'all_angles':{'limit':2}})}
        self.assertEqual(classify(row,groups),'outside_observer_time_envelope')
        row['exclusion']='observer_clock_interval'
        self.assertEqual(classify(row,groups),'excluded')


if __name__=='__main__':unittest.main()
