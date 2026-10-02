import importlib.util,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('context_adapter',D/'owned_context_pose_helper_14188_v1.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='context-cpu-',dir=m.ROOT/'.scratch');self.demo=Path(self.temp.name)/'fixture.dem';self.demo.write_bytes(b'CPU admission only');self.pin=m.sha(self.demo)
    def tearDown(self):self.temp.cleanup()
    def helper(self):return m.load_helper(self.demo,self.pin)
    def test_actual_current_source_tables_and_all_old_static_pins(self):self.assertEqual(len(m.verify_static()['files']),34)
    def test_actual_config_enables_only_three_existing_observers(self):
        helper=self.helper();text=helper.tick_config(5676,0x17d81a5)
        self.assertEqual(text,'mode off\nrecord_poses on\nrecord_stride tick\nrecord_pose_stop_after_server_tick 5676\nrecord_pose_full_handle 0x017d81a5\nrecord_pose_weapon on\nrecord_pose_ag2 on\nrecord_pose_import on\n')
        self.assertEqual(helper.SAFE_CONFIG,'mode off\nrecord_poses off\nrecord_stride frame\n')
    def test_sentinel_overflow_missing_and_slotzero_refuse_before_native(self):
        helper=self.helper()
        for h in (None,0,0xffffffff,0xfffffffe,0x8000,0x100000000):
            with self.subTest(h=h),self.assertRaisesRegex(ValueError,'Exact target'):helper.cmd_snapshot(types.SimpleNamespace(target_handle=h,already_paused=True))
    def test_nonordinary_and_nonpositive_cutoff_refuse(self):
        helper=self.helper()
        with self.assertRaisesRegex(ValueError,'Ordinary'):helper.cmd_snapshot(types.SimpleNamespace(target_handle=0x17d81a5,already_paused=False))
        with self.assertRaisesRegex(ValueError,'positive'):helper.tick_config(0,0x17d81a5)
    def test_duplicate_flags_writer_mode_and_non_tick_configs_refuse(self):
        good=self.helper().tick_config(5676,0x17d81a5)
        for bad in (good,good.replace('mode off','mode on'),good.replace('record_stride tick','record_stride frame'),'mode off\nrecord_poses on\nrecord_stride tick\n'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):m.append_observers(bad)
    def test_wrong_demo_pin_retains_parent_refusal(self):
        helper=self.helper()
        with self.assertRaisesRegex(ValueError,'explicit new adapter'):helper.verify_demo_pin(self.demo,'0'*64)
    def test_changed_current_observer_source_refuses(self):
        original=m.sha
        def altered(p):return '0'*64 if Path(p)==m.SOURCE_ROOT/'render_pose.rs' else original(p)
        with patch.object(m,'sha',side_effect=altered),self.assertRaisesRegex(ValueError,'observer source'):m.verify_static()
if __name__=='__main__':unittest.main(verbosity=2)
