import unittest
from .validate_native_playback_2000943_v1 import passed,exact_seeks_passed


class ExactSeekGateTests(unittest.TestCase):
    def report(self):
        return dict(state='completed_observations',exact_seeks=True,seeks_only=True,fatal_lines=[],
                    owned_process_closed=True,process_exit_code=0,source_unchanged=True,runtime_unchanged=True,
                    version_unchanged=True,alias_removed=True,seeks=[dict(target=100,acknowledged=True,
                    actual_paused_label=100,stable_paused_label=True)])

    def test_exact_only_is_not_a_full_traversal_pass(self):
        r=self.report();self.assertTrue(exact_seeks_passed(r,[100]));self.assertFalse(passed(r,[100]))

    def test_acknowledgement_without_exact_stable_label_is_insufficient(self):
        for update in [dict(actual_paused_label=101),dict(stable_paused_label=False)]:
            r=self.report();r['seeks'][0].update(update);self.assertFalse(exact_seeks_passed(r,[100]))
        r=self.report();r['owned_process_closed']=False;self.assertFalse(exact_seeks_passed(r,[100]))


if __name__=='__main__':unittest.main()
