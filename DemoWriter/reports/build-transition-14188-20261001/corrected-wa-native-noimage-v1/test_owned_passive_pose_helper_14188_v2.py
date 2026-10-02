import importlib.util,tempfile,unittest,types,json,ast
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).with_name('owned_passive_pose_helper_14188_v2.py');s=importlib.util.spec_from_file_location('passive_adapter',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pose-cpu-',dir=str(m.ROOT/'.scratch'));self.p=Path(self.temp.name)/'fixture.dem';self.p.write_bytes(b'CPU non-native admission fixture');self.h=m.sha(self.p)
    def tearDown(self):self.temp.cleanup()
    def helper(self):return m.load_helper(self.p,self.h)
    def test_original31_and_ancestry3_closedpins(self):self.assertEqual(len(m.verify_static()['files']),34)
    def test_explicit_new_demo_guard_wrongsha_and_otherpath(self):
        x=self.helper();x.verify_demo_pin(self.p,self.h.lower())
        for p,h in [(self.p,'0'*64),(self.p.with_name('other.dem'),self.h)]:
            with self.assertRaisesRegex(ValueError,'explicit new adapter'):x.verify_demo_pin(p,h)
    def test_actual_config_off_stridetick_exacthandle_cutoff_noimport(self):
        x=self.helper();t=x.tick_config(5676,0x17d81a5);self.assertEqual(t,'mode off\nrecord_poses on\nrecord_stride tick\nrecord_pose_stop_after_server_tick 5676\nrecord_pose_full_handle 0x017d81a5\n');self.assertEqual(x.SAFE_CONFIG,'mode off\nrecord_poses off\nrecord_stride frame\n')
    def test_target_absent_sentinel_indexzero_rejects_before_probe(self):
        x=self.helper()
        for h in [None,0,0xffffffff,0xfffffffe,0x8000,0x100000000]:
            with self.assertRaisesRegex(ValueError,'Exact target'):x.cmd_snapshot(types.SimpleNamespace(target_handle=h,already_paused=True))
    def test_nonordinary_snapshot_rejects_before_process_api(self):
        with self.assertRaisesRegex(ValueError,'Ordinary'):self.helper().cmd_snapshot(types.SimpleNamespace(target_handle=0x17d81a5,already_paused=False))
    def test_native_cutoff_nonpositive_rejects(self):
        with self.assertRaisesRegex(ValueError,'positive'):self.helper().tick_config(0,0x17d81a5)
    def test_original_config_source_defaults_and_currentrecordonly(self):
        pins=m.verify_static();root=Path('H:/ag2-parity/native-finalization-20260930/ag2-actual-import-v8-json-serialization-candidate/src');text=(root/'entities.rs').read_text()
        for field in ['record_pose_weapon','record_pose_ag2','record_pose_import']:self.assertIn('let mut '+field+' = false;',text)
        render=(root/'render_pose.rs').read_text();self.assertIn('install_inner(base, &P9DDF_PROFILE, false, true)',render)
        self.assertIn('pub unsafe fn install_record_only',render)
if __name__=='__main__':unittest.main(verbosity=2)
