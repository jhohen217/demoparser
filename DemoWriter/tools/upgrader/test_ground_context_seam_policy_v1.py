import copy
import unittest
from .ground_context_seam_policy_v1 import classify,preserve_settled_groups,domain_coverage


class GroundPolicyTests(unittest.TestCase):
    def test_unknown_history_cannot_pass_a_covered_group(self):
        row=dict(group='key',exclusion=None,source_ground_context={'qualified':False})
        self.assertEqual(classify(row,{'key':{'covered':True}}),'unqualified_source_ground_history')

    def test_original_numeric_classification_is_unchanged(self):
        row=dict(group='key',exclusion=None,source_ground_context={'qualified':True},
                 observer_time={'observer_time_metrics':{'rate':2}})
        groups={'key':dict(covered=True,metric_limits={'rate':{'limit':3}})}
        self.assertEqual(classify(row,groups),'within_observer_time_envelope')
        row['observer_time']['observer_time_metrics']['rate']=4
        self.assertEqual(classify(row,groups),'outside_observer_time_envelope')

    def test_settled_limits_and_witnesses_cannot_change(self):
        old={'base':dict(pairs=31,covered=True,metric_limits={'m':dict(limit=2,maximum_witness={'label':10})})}
        current={'base|ground_phase:settled_grounded>settled_grounded':copy.deepcopy(old['base'])}
        preserve_settled_groups(old,current)
        current[next(iter(current))]['metric_limits']['m']['limit']=2.1
        with self.assertRaises(ValueError):preserve_settled_groups(old,current)

    def test_landing_coverage_cannot_be_borrowed_from_settled(self):
        groups={'a|ground_phase:settled_grounded>settled_grounded':dict(covered=True,pairs=1000),
                'b|ground_phase:landing_recovery>landing_recovery':dict(covered=False,pairs=29)}
        self.assertEqual(domain_coverage(groups),{'settled_grounded>settled_grounded':1000})


if __name__=='__main__':unittest.main()
