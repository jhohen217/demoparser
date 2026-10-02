"""Execute actual successors with inherited external-effect mocks only."""
import types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
p=HERE/'test_pose_attachment_flow_14188_v12.py'
t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v12.py','run_corrected_combined_exact_pose_14188_v14.py').replace('run_named_weapon_attachment_14188_v7.py','run_named_weapon_attachment_14188_v8.py').replace('corrected-combined-context-pose-run.14188.v12','corrected-combined-context-pose-run.14188.v14').replace('named-weapon-attachment-run.14188.v7','named-weapon-attachment-run.14188.v8').replace("'adapter':'fast-owned-session-guard.14188.v2'","'adapter':'fast-owned-session-guard.14188.v3'")
module=types.ModuleType('actual_fourteen_flow');module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__)
for mod in module.modules:
    actual=(mod.m if hasattr(mod,'m') else mod.module.m)
    # The real overlapping socket transport is independently covered by the
    # Noimage14 tests. This fixture stubs only the external socket handoff.
    actual.simple.refresh_owned_connection=lambda nc,transaction_close:''
class StartupFailure(unittest.TestCase):
    def test_installer_failure_closes_socket_and_still_finishes_both_production_flows(self):
        for mod in module.modules:
            actual=(mod.m if hasattr(mod,'m') else mod.module.m)
            closed=[]
            original=actual.simple.record_console_commands
            def fail(nc,*args):
                prior=nc.close
                def close():closed.append(True);return prior()
                nc.close=close
                raise ValueError('CPU external worker initialization failure')
            with self.subTest(module=mod.__name__),patch.object(actual.simple,'record_console_commands',side_effect=fail):
                runner=(mod.Tests() if hasattr(mod,'Tests') else mod.module.Tests())
                r,e,ex=runner.run_flow()
                self.assertIsInstance(ex,ValueError);self.assertIn('initialization failure',r['failure']['message']);self.assertEqual(len(closed),1);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear'])
if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in module.modules)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(StartupFailure))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    assert len(module.WORKERS)==10 and all(w=={'install':1,'close':1} for w in module.WORKERS),'Successful worker installations not retired exactly once'
    raise SystemExit(not result.wasSuccessful())
