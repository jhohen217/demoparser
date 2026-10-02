import importlib.util,sys,unittest
from pathlib import Path

SRC=Path('reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/run_cumulative_animtime_attachment_diagnostic_14188_v2.py')
spec=importlib.util.spec_from_file_location('animtime_v2_under_test',SRC);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

class FakeNetCon:
    def __init__(self,values,elapsed=0.0):self.values=list(values);self.elapsed=elapsed;self.calls=[]
    def stable_tick(self,reads=3,timeout=10.0):
        self.calls.append((reads,timeout))
        if self.elapsed>timeout:raise TimeoutError('virtual poll budget exhausted')
        return self.values.pop(0)

class AnimtimeCursorBudgetTests(unittest.TestCase):
    def setUp(self):
        self.base,*_=m.parent.v3.load_base('v20')
        self.simple=self.base.simple
        self.original=m.install_exact_tick_budget(self.simple)

    def tearDown(self):self.simple.exact_tick=self.original

    def test_slow_but_stable_target_passes_two_fresh_holds(self):
        nc=FakeNetCon([1549,1549,1549],elapsed=11.0)
        original_stable=nc.stable_tick
        result=self.simple.exact_tick(nc,1549)
        self.assertEqual(result['demo_tick_reads'],[1549,1549])
        # Once exact_tick returns, the temporary instance shim is gone.
        self.assertIs(nc.stable_tick.__func__,original_stable.__func__)
        self.assertIs(nc.stable_tick.__self__,original_stable.__self__)
        self.assertEqual(nc.calls,[(3,20),(3,20)])

    def test_changed_tick_still_fails_the_frozen_exact_assertion(self):
        nc=FakeNetCon([1549,1550],elapsed=11.0)
        with self.assertRaisesRegex(ValueError,'Public cursor differs'):
            self.simple.exact_tick(nc,1549)
        self.assertEqual(nc.calls,[(3,20),(3,20)])

    def test_non_exact_tick_read_keeps_original_deadline_and_arguments(self):
        nc=FakeNetCon([1549],elapsed=7.0)
        self.assertEqual(nc.stable_tick(3,8),1549)
        self.assertEqual(nc.calls,[(3,8)])

    def test_inherited_five_second_request_is_not_rewritten(self):
        nc=FakeNetCon([1549],elapsed=6.0)
        with self.assertRaisesRegex(TimeoutError,'virtual poll budget'):
            nc.stable_tick(3,5)
        self.assertEqual(nc.calls,[(3,5)])

    def test_saved_v2_plan_reconstructs_through_real_prepare(self):
        plan=Path('reports/build-transition-14188-20261001/awp-animtime-native-premise-schedule-v2/animtime-attachment-plan-v5.json')
        reconstructed=m.reconstruct_plan(plan,m.sha(plan))
        self.assertEqual(reconstructed,m.read(plan))
        self.assertFalse(Path(reconstructed['output']).exists())
        self.assertEqual(len(reconstructed['pins']),197)
        self.assertEqual(reconstructed['stable_exact_cursor_budget']['effective_timeout_seconds'],20)

    def test_production_v3_loader_installs_and_restores_budget_wrapper(self):
        v3=m.parent.v3
        original_loader,patched=m.install_runtime_budget(v3)
        try:
            base,*_=v3.load_base('v20')
            nc=FakeNetCon([1549,1549],elapsed=11.0)
            self.assertEqual(base.simple.exact_tick(nc,1549)['demo_tick_reads'],[1549,1549])
            self.assertEqual(nc.calls,[(3,20),(3,20)])
            self.assertTrue(patched)
        finally:m.restore_runtime_budget(v3,original_loader,patched)
        self.assertIs(v3.load_base,original_loader)
        for simple,original in patched:self.assertIs(simple.exact_tick,original)

if __name__=='__main__':unittest.main(verbosity=2)
