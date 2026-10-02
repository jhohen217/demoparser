import importlib.util,sys,unittest
from pathlib import Path
SRC=Path('reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/run_cumulative_animtime_attachment_diagnostic_14188_v1.py')
spec=importlib.util.spec_from_file_location('animtime_under_test',SRC);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
class AnimtimeAdmissionTests(unittest.TestCase):
    def test_actual_application_and_cached_ancestry_rejoin(self):
        a=m.verify_application_core();b=m.verify_cached_ancestry()
        self.assertEqual(a['candidate_sha256'],m.DEMO_SHA)
        self.assertEqual([x['tick'] for x in a['writes']],[1549,1702])
        self.assertEqual(b['ac605_sha256'],m.AC605_SHA)
        self.assertFalse(a['acceptance'])
    def test_fresh_complete_preservation_report_rejoins(self):
        r=m.verify_new_preservation(m.PRESERVATION,m.PRESERVATION_SHA)
        self.assertEqual(r['raw_frames_changed_ticks'],[1549,1702])
        self.assertTrue(r['all_other_rows_ordered_equal'])
        self.assertFalse(r['native_acceptance'])
    def test_saved_plan_reconstructs_through_real_prepare_without_output(self):
        plan=Path('reports/build-transition-14188-20261001/awp-animtime-native-premise-schedule-v2/animtime-attachment-plan-v3.json')
        reconstructed=m.reconstruct_plan(plan,m.sha(plan))
        self.assertEqual(reconstructed,m.read(plan))
        self.assertFalse(Path(reconstructed['output']).exists())
        self.assertEqual(len(reconstructed['pins']),196)
    def test_changed_tick_value_refused(self):
        rows=m.read(m.SCHEDULE)['writes'];rows[0]['value']['value']=114170
        with self.assertRaisesRegex(ValueError,'Only the observed AnimTime'):
            m.validate_schedule_rows(rows)
    def test_removed_restore_refused(self):
        rows=m.read(m.SCHEDULE)['writes'][:1]
        with self.assertRaisesRegex(ValueError,'Only the observed AnimTime'):
            m.validate_schedule_rows(rows)
    def test_extra_cell_refused(self):
        rows=m.read(m.SCHEDULE)['writes']+[dict(m.read(m.SCHEDULE)['writes'][0],tick=1550)]
        with self.assertRaisesRegex(ValueError,'Only the observed AnimTime'):
            m.validate_schedule_rows(rows)
if __name__=='__main__':unittest.main(verbosity=2)
