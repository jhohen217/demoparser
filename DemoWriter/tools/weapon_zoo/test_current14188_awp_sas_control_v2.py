import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

PATH=Path(__file__).with_name('current14188_awp_sas_control_v2.py')
spec=importlib.util.spec_from_file_location('awp_sas_control_v2_tests',PATH)
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)

BASELINES=[{'path':p,'expected_sha256':h,'observed_sha256':h,'matches':True} for p,h in M.BASELINE_ROWS.items()]
def census(ports=None,apps=None):
    return {'schema':'conversion-lane-read-only-census.14188.v2','build_manifest_sha256':M.MANIFEST_SHA,
      'apps':[] if apps is None else apps,'ports':[] if ports is None else ports,'baselines':copy.deepcopy(BASELINES),
      'latest_all_nvidia_provider_event':{'provider':'nvlddmkm','id':153,'record_id':76139}}

class CensusAndPrivateArtifactTests(unittest.TestCase):
    def test_cleared_pre_census(self):
        out=M.validate_full_census(census(),pre=True)
        self.assertEqual(out,{'pass':True,'time_wait_drain':False})

    def test_no_prelaunch_app(self):
        with self.assertRaisesRegex(RuntimeError,'application'):
            M.validate_full_census(census(apps=[{'Name':'cs2.exe'}]),pre=True)

    def test_only_pid_zero_timewait_drains(self):
        row={'State':'TIME_WAIT','OwningProcess':0,'LocalPort':31402,'RemotePort':31402}
        self.assertTrue(M.validate_full_census(census([row]),pre=False,allow_timewait=True)['time_wait_drain'])
        with self.assertRaisesRegex(RuntimeError,'non-drainable'):
            M.validate_full_census(census([dict(row,OwningProcess=1234)]),pre=False,allow_timewait=True)
        with self.assertRaisesRegex(RuntimeError,'non-drainable'):
            M.validate_full_census(census([dict(row,State='ESTABLISHED')]),pre=False,allow_timewait=True)
        with self.assertRaisesRegex(RuntimeError,'non-drainable'):
            M.validate_full_census(census([row]),pre=False,allow_timewait=False)

    def test_baseline_and_nvidia_changes_fail(self):
        bad=census();bad['baselines'][0]['matches']=False
        with self.assertRaisesRegex(RuntimeError,'baseline'):
            M.validate_full_census(bad,pre=True)
        bad=census();bad['latest_all_nvidia_provider_event']['record_id']+=1
        with self.assertRaisesRegex(RuntimeError,'NVIDIA'):
            M.validate_full_census(bad,pre=False)

    def test_renamed_material_is_path_scoped_not_name_scoped(self):
        self.assertTrue(M.is_material_exec_path(r'b:\KAJIYA-MAIN\target\conversation-runs\renamed.exe'))
        self.assertFalse(M.is_material_exec_path(r'B:\kajiya-main\target\conversation-runs-old\renamed.exe'))
        self.assertFalse(M.is_material_exec_path(r'C:\temp\renamed.exe'))

    def test_material_scan_uses_executable_path(self):
        class P:
            returncode=0;stdout='[]';stderr=''
        old=M.subprocess.run
        seen=[]
        def fake(argv,**kwargs):seen.append(kwargs.get('script','') or (argv[-1] if argv else ''));return P()
        M.subprocess.run=fake
        try:M.renamed_material_paths()
        finally:M.subprocess.run=old
        self.assertIn('ExecutablePath',seen[0])
        self.assertIn('Get-CimInstance Win32_Process',seen[0])

    def test_copy_exclusive_pins_identical_bytes_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'source.dem';dst=Path(td)/'copy.dem';src.write_bytes(b'demo bytes')
            M.copy_exclusive(src,dst)
            self.assertEqual(M.sha(src),M.sha(dst))
            with self.assertRaisesRegex(RuntimeError,'already exists'):
                M.copy_exclusive(src,dst)

    def test_preflight_path_violation_fails_before_popen(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'out'
            cfg=M.base.Config(M.base.CS2_EXE,out)
            launches=[]
            runner=M.AWPControlV2(cfg,popen=lambda *a,**k: launches.append(a))
            old_manifest=M.manifest_inputs;old_collect=M.AWPControlV2._collect_full_census
            M.manifest_inputs=lambda:{'sha256':M.MANIFEST_SHA,'files':[]}
            M.AWPControlV2._collect_full_census=lambda self,tag:(census(),0,[{'pid':5,'name':'renamed.exe','path':M.MATERIAL_PREFIX+r'\renamed.exe'}],Path(td)/'census.json')
            try:
                with self.assertRaisesRegex(RuntimeError,'renamed Material'):
                    runner.run()
            finally:
                M.manifest_inputs=old_manifest;M.AWPControlV2._collect_full_census=old_collect
            self.assertEqual(launches,[])
            self.assertFalse(out.exists())

    def test_record_name_checked_before_any_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            cfg=M.base.Config(M.base.CS2_EXE,Path(td)/'out')
            runner=M.AWPControlV2(cfg)
            runner.demo_source=Path(td)/f'{runner.record_stem}.dem'
            runner.demo_source.write_bytes(b'preexisting')
            calls=[];old=M.base.DeagleControl._send
            M.base.DeagleControl._send=lambda *a,**k:calls.append(a)
            try:
                with self.assertRaisesRegex(RuntimeError,'must be absent'):
                    runner._send(f'tv_record "{runner.record_stem}"','record-start')
            finally:M.base.DeagleControl._send=old
            self.assertEqual(calls,[])

    def test_run_binds_prechecked_unique_record_token_without_launching(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'out'
            runner=M.AWPControlV2(M.base.Config(M.base.CS2_EXE,out))
            token=runner.record_token
            old_manifest=M.manifest_inputs;old_collect=M.AWPControlV2._collect_full_census
            old_post=M.AWPControlV2._post_census;old_run=M.base.DeagleControl.run
            M.manifest_inputs=lambda:{'sha256':M.MANIFEST_SHA,'files':[]}
            def fake_collect(self,tag):
                path=Path(td)/f'{tag}.json';path.write_text(json.dumps(census()),encoding='utf-8')
                return census(),0,[],path
            M.AWPControlV2._collect_full_census=fake_collect
            M.AWPControlV2._post_census=lambda self,normal_exit:{'pass':True,'attempts':[]}
            observed=[]
            def fake_run(base_self):
                out.mkdir()
                launch_token=M.base.secrets.token_hex(16)
                observed.append(launch_token)
                base_self.result.update({'status':'failed_or_unqualified','normal_quit_sent':False})
                return base_self.result
            M.base.DeagleControl.run=fake_run
            try:
                result=runner.run()
            finally:
                M.manifest_inputs=old_manifest;M.AWPControlV2._collect_full_census=old_collect
                M.AWPControlV2._post_census=old_post;M.base.DeagleControl.run=old_run
            self.assertEqual(observed,[token])
            self.assertEqual(runner.demo_source.name,f'ag2_deagle_{token}.dem')
            self.assertFalse(runner.demo_source.exists())
            self.assertEqual(result['full_census']['pass'],False)

    def test_post_census_exception_preserves_completed_run_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'out';runner=M.AWPControlV2(M.base.Config(M.base.CS2_EXE,out))
            old_manifest=M.manifest_inputs;old_collect=M.AWPControlV2._collect_full_census
            old_post=M.AWPControlV2._post_census;old_run=M.base.DeagleControl.run
            M.manifest_inputs=lambda:{'sha256':M.MANIFEST_SHA,'files':[]}
            def fake_collect(self,tag):
                path=Path(td)/f'{tag}.json';path.write_text(json.dumps(census()),encoding='utf-8')
                return census(),0,[],path
            M.AWPControlV2._collect_full_census=fake_collect
            M.AWPControlV2._post_census=lambda self,normal_exit:(_ for _ in ()).throw(OSError('census read failure'))
            def fake_run(base_self):
                out.mkdir()
                M.base.secrets.token_hex(16)
                base_self.result.update({'status':'captured_pending_sourcetv_qualification','normal_quit_sent':True,
                    'exit_code':0,'owned_pid_absent':True,'all_cs2_absent':True,'port_clear':True})
                return base_self.result
            M.base.DeagleControl.run=fake_run
            try:result=runner.run()
            finally:
                M.manifest_inputs=old_manifest;M.AWPControlV2._collect_full_census=old_collect
                M.AWPControlV2._post_census=old_post;M.base.DeagleControl.run=old_run
            self.assertTrue(result['normal_quit_sent'])
            self.assertEqual(result['exit_code'],0)
            self.assertEqual(result['status'],'failed_or_unqualified')
            self.assertIn('census read failure',result['full_census']['post_cleanup']['error'])
            self.assertTrue((out/'result.json').is_file())

if __name__=='__main__':unittest.main(verbosity=2)
