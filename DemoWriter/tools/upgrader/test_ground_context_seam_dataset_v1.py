import copy
import unittest
from .ground_context_seam_dataset_v1 import condition
from .ground_context_validation_plan_v1 import validate_focus


class GroundContextDatasetTests(unittest.TestCase):
    def test_context_changes_group_only_and_preserves_metrics(self):
        raw=[dict(group='base',previous_demo_label=10,demo_label=11,metrics={'value':2},observer_time={'rate':3})]
        saved=copy.deepcopy(raw)
        contexts=[dict(label=i,body_sample=dict(context='landing_recovery',landing_age_server_ticks=i-9))for i in (10,11)]
        result=condition(raw,contexts)
        self.assertEqual(raw,saved)
        self.assertEqual(result[0]['group'],'base|ground_phase:landing_recovery>landing_recovery')
        self.assertEqual(result[0]['metrics'],raw[0]['metrics'])
        self.assertEqual(result[0]['observer_time'],raw[0]['observer_time'])

    def test_unknown_history_is_explicit_not_silently_removed(self):
        rows=[dict(group='base',previous_demo_label=10,demo_label=11)]
        contexts=[dict(label=10,body_sample={'context':'unqualified_history'}),dict(label=11,body_sample={'context':'landing_recovery'})]
        result=condition(rows,contexts)
        self.assertEqual(len(result),1)
        self.assertFalse(result[0]['source_ground_context']['qualified'])

    def test_existing_exclusions_are_preserved(self):
        original=[dict(group=None,previous_demo_label=10,demo_label=11,exclusion='post_seek_settling')]
        self.assertEqual(condition(original,[]),original)

    def test_both_full_independent_scopes_are_required(self):
        starts=list(range(100,1000,100));spans=[[s+5,s+27]for s in starts]
        for mode in ('settled-control','landing-control'):
            validate_focus(mode,starts,spans,[])
            with self.assertRaises(ValueError):validate_focus(mode,starts[:-1],spans[:-1],[])
        validate_focus('candidate',[428],[[437,455]],[[448,449],[449,450],[450,451]])
        with self.assertRaises(ValueError):validate_focus('candidate',[428],[[440,455]],[[448,449],[449,450],[450,451]])


if __name__=='__main__':unittest.main()
