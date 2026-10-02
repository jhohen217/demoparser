import importlib.util,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
def mod(name,file):
    s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=mod('async_v5','run_corrected_combined_noimage_14188_v5.py');old=mod('async_v4_cases','test_noimage_async_ack_14188_v4.py');flow=mod('async_v5_flow','test_noimage_flow_14188_v5.py')
old.m=m
class ActualV5Acks(old.AckTests):
    def test_actual_full_execute_accepts_async_initial_and_post_eof_once(self):
        from unittest.mock import patch
        original=flow.old.Net.command
        def command(n,c,timeout):
            reply=original(n,c,timeout);return 'Restarting demo...\n' if any(v.startswith('playdemo') for v in c) else reply
        with patch.object(flow.old.Net,'command',command),patch.object(flow.old.Net,'drain',lambda n,s:'Playing demo from final.dem\n',create=True):r,e,ex=flow.Flow().run_flow()
        self.assertIsNone(ex);self.assertTrue(r['full_playback']['pass']);self.assertTrue(r['restart_after_eof']['fresh_restart']);self.assertEqual(len(r['snapshots']),9);self.assertEqual(len(r['extra_wf2_snapshots']),6)
if __name__=='__main__':unittest.main(verbosity=2)
