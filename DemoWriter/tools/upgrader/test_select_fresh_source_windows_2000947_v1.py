import unittest
from .select_fresh_source_windows_2000947_v1 import choose


class SourceSelectionTests(unittest.TestCase):
    def pool(self):
        return [dict(case=case,repeat=i,source_ineligibility=[]) for case in ('a','b','c') for i in range(5)]

    def test_first_three_in_each_original_case_are_kept(self):
        actual=choose(['a','b','c'],self.pool(),3)
        self.assertEqual([(r['case'],r['repeat'])for r in actual],[(case,i)for case in ('a','b','c')for i in range(3)])

    def test_source_exclusion_uses_next_original_repeat(self):
        pool=self.pool();pool[1]['source_ineligibility']=[{'reason':'recent_eye_angle_jump'}]
        actual=choose(['a','b','c'],pool,3)
        self.assertEqual([r['repeat']for r in actual if r['case']=='a'],[0,2,3])
        self.assertEqual(len(pool),15)

    def test_insufficient_scope_is_refused(self):
        pool=self.pool()
        for r in pool[:3]:r['source_ineligibility']=[{'reason':'airborne'}]
        with self.assertRaises(ValueError):choose(['a','b','c'],pool,3)

    def test_reordering_or_omitted_repetitions_are_refused(self):
        pool=self.pool();pool[0],pool[1]=pool[1],pool[0]
        with self.assertRaises(ValueError):choose(['a','b','c'],pool,3)


if __name__=='__main__':unittest.main()
