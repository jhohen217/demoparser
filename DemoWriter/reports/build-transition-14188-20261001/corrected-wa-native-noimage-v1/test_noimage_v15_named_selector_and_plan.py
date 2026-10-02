import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'run_corrected_combined_noimage_14188_v15.py'
ROOT = HERE.parents[2]
DEMO = ROOT / '.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
DEMO_SHA = '198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'

spec = importlib.util.spec_from_file_location('noimage_v15_test', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class NoimageV15Tests(unittest.TestCase):
    def test_fresh_candidate_plan_binds_all_five_seeks_and_no_images(self):
        out = ROOT / '.scratch/noimage-v15-test-output-not-created'
        plan = module.prepare(out, DEMO, DEMO_SHA)
        self.assertEqual(plan['candidate_sha256'], DEMO_SHA)
        self.assertEqual(plan['schema'], 'corrected-combined-noimage-native-plan.14188.v15')
        self.assertEqual(plan['checkpoint_seeks'], [600, 2000, 5200, 3900, 7750])
        self.assertEqual(plan['stage_order'][:3], [
            'continuous_full_playback', 'restart_progress_pause', 'five_checkpoint_seeks'])
        self.assertEqual(plan['full_playback_last_tick'], 7859)
        self.assertIs(plan['images_requested'], False)
        self.assertIs(plan['native_execution_performed'], False)
        self.assertEqual(plan['expected_nvidia_event_record_id'], 76277)
        self.assertEqual(plan['fps_max'], 30)
        self.assertEqual(plan['pins'][str(module.NAMED_SELECTOR_PATH)], module.NAMED_SELECTOR_SHA)
        self.assertIn(str(Path(module.NAMED_SELECTOR.NAMES)), plan['pins'])
        self.assertFalse(out.exists())

    def test_select_chase_is_a_single_v3_named_selector_transaction(self):
        nc, sess, out = object(), object(), Path('C:/fixture/out')
        names, observe = object(), object()
        expected = {'identity_diagnostic_admitted': True}
        with patch.object(module.NAMED_SELECTOR, 'select', return_value=expected) as select:
            got = module.select_chase(nc, 1549, 326, sess, out, names, observe, 'checkpoint1549')
        self.assertIs(got, expected)
        select.assert_called_once_with(nc, 1549, 326, sess, out, names, observe,
                                       module.exact_tick, module.write,
                                       attempt_label='checkpoint1549')

    def test_selector_hash_mismatch_fails_before_selection(self):
        with patch.object(module, 'sha', return_value='0' * 64), \
             patch.object(module.NAMED_SELECTOR, 'select') as select:
            with self.assertRaisesRegex(ValueError, 'selector V3 changed'):
                module.select_chase(object(), 600, 298, object(), Path('C:/fixture/out'),
                                    object(), object(), 'checkpoint600')
        select.assert_not_called()

    def test_no_numeric_chase_scan_or_spec_next_remains_in_successor(self):
        source = SCRIPT.read_text(encoding='utf-8')
        start = source.index('def select_chase(')
        end = source.index('\ndef attach_fast_ownership_queries', start)
        body = source[start:end]
        self.assertIn('NAMED_SELECTOR.select', body)
        self.assertNotIn('spec_next', body)
        self.assertNotIn('range(16)', body)

    def test_v14_is_pinned_as_parent_and_unchanged(self):
        parent = HERE / 'run_corrected_combined_noimage_14188_v14.py'
        self.assertEqual(module.sha(parent), '04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841')


if __name__ == '__main__':
    unittest.main()
