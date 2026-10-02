"""Actual passive factory/Session composition, with only read-only OS I/O mocked."""
import copy,importlib.util,json,subprocess,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m);return m
pose=load(HERE/'owned_passive_pose_helper_14188_v2.py','passive_actual_composition_adapter')
simple=load(HERE/'run_corrected_combined_noimage_14188_v14.py','actual_noimage_transport_composition')
fast=load(pose.ROOT/'tools/ag2_reenact_pilot/fast_owned_guard_14188_v3.py','actual_existing_fast_backend')
PLAN=HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/pose16-root-plan.json'
class Tests(unittest.TestCase):
    def setUp(self):
        p=json.loads(PLAN.read_text());self.helper=pose.load_helper(Path(p['candidate']),p['candidate_sha256'])
    def test_actual_factory_has_direct_pinned_guard_not_noimage_wrapper(self):
        m=self.helper;f=m.Session.assert_owned
        self.assertIs(f.__globals__,m.__dict__);self.assertIs(f.__globals__['base'],m.base);self.assertIsNone(f.__closure__);self.assertFalse(hasattr(f,'_v4_original_assert'));self.assertFalse(hasattr(f,'_v4_natural_exit_adapter'));self.assertEqual(Path(f.__code__.co_filename),pose.SOURCE)
        with self.assertRaisesRegex(fast.FastGuardError,'_v4_natural_exit_adapter wrapper is absent'):fast.resolve_guard_namespace(m)
    def test_actual_noimage_attach_refuses_before_worker_or_os_process(self):
        session=self.helper.Session.__new__(self.helper.Session);nc=types.SimpleNamespace(session=session)
        with patch.object(subprocess,'Popen',side_effect=AssertionError('OS launch forbidden')) as launches:
            with self.assertRaisesRegex(ValueError,'Pinned natural-exit wrapper helper closure absent'):simple.attach_fast_ownership_queries(nc,HERE)
            launches.assert_not_called()
    def test_actual_passive_base_uses_exact_existing_fixed_worker_query(self):
        commands=[]
        with patch.object(self.helper.base,'ps_json',side_effect=lambda command:commands.append(command) or []):self.assertEqual(self.helper.base.game_processes(),[])
        self.assertEqual(commands,[fast.PROCESS_CENSUS_COMMAND])
    def test_original_actual_guard_retains_all_owner_failures(self):
        m=self.helper;method=m.Session.assert_owned;session=m.Session.__new__(m.Session);session.port=31402;session.data={'cs2_pid':123,'owner_token':'cpu_exact_token','cs2_creation':'EXACT_CREATION','expected_process_start_utc_ticks':9876}
        row={'ProcessId':123,'Name':'cs2.exe','CreationDate':'EXACT_CREATION','ExecutablePath':str(m.CS2),'CommandLine':'+echo cpu_exact_token'}
        def run(rows,ticks,ports):
            with patch.object(m.base,'game_processes',return_value=rows),patch.object(m,'process_start_utc_ticks',return_value=ticks),patch.object(m.base,'port_owners',return_value=ports):session.assert_owned()
        run([row],9876,{123})
        for rows,ticks,ports in [([],9876,{123}),([dict(row,CreationDate='REUSED')],9876,{123}),([dict(row,CommandLine='+echo different')],9876,{123}),([row],9877,{123}),([row,dict(row,ProcessId=456,Name='HLAE.exe')],9876,{123}),([row],9876,{123,456})]:
            with self.assertRaises(SystemExit):run(rows,ticks,ports)
        self.assertIs(m.Session.assert_owned,method);self.assertFalse(hasattr(method,'_v4_original_assert'))
if __name__=='__main__':unittest.main(verbosity=2)
