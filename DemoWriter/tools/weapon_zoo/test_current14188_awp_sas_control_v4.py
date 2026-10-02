import hashlib, importlib.util, json, tempfile, unittest
from pathlib import Path

PATH=Path(__file__).with_name('current14188_awp_sas_control_v4.py')
spec=importlib.util.spec_from_file_location('awp_sas_control_v4_tests',PATH)
M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)

def save_plan(root):
    p=root/'plan.json';data=M.plan_summary()
    with p.open('x',encoding='utf-8',newline='\n') as f:f.write(json.dumps(data,indent=2,sort_keys=True)+'\n')
    return p,M.sha(p)

def good_census():
    rows=[{'path':p,'expected_sha256':h,'observed_sha256':h,'matches':True} for p,h in M.BASELINE_ROWS.items()]
    return {'schema':'conversion-lane-read-only-census.14188.v2','build_manifest_sha256':M.MANIFEST_SHA,
        'apps':[],'ports':[],'baselines':rows,'latest_all_nvidia_provider_event':{'provider':'nvlddmkm','id':153,'record_id':76139}}

def install_fake_preflight(monkey_after=None):
    def fake_collect(self,tag):
        path=TEST_ROOT/f'{tag}-{len(getattr(self,"full_census_rows",[]))}.json'
        path.write_text(json.dumps(good_census()),encoding='utf-8')
        if monkey_after is not None:monkey_after()
        return good_census(),0,[],path
    M.AWPControlV4._collect_full_census=fake_collect

TEST_ROOT=Path(M.ROOT)/'.scratch'/'awp-control-v4-cpu-tests'
TEST_ROOT.mkdir(parents=True,exist_ok=True)

class SavedPlanAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
        self.root=Path(self.temp.name)
        self.plan,self.plan_sha=save_plan(self.root)
        self.old_collect=M.AWPControlV4._collect_full_census
        self.old_post=M.AWPControlV4._post_census
        self.old_base_run=M.base.DeagleControl.run
        self.old_manifest=M.manifest_inputs
        self.old_sha=M.sha
    def tearDown(self):
        M.AWPControlV4._collect_full_census=self.old_collect
        M.AWPControlV4._post_census=self.old_post
        M.base.DeagleControl.run=self.old_base_run
        M.manifest_inputs=self.old_manifest
        M.sha=self.old_sha
        self.temp.cleanup()
    def runner(self,raw_popen):
        return M.AWPControlV4(M.base.Config(M.base.CS2_EXE,self.root/'out'),popen=raw_popen,snapshot=lambda:{'processes':[],'listeners':[]})
    def fake_base_run(self,base_self):
        base_self.cfg.out.mkdir()
        base_self.popen(['synthetic-no-native'],cwd='.',stdin=None,stdout=None,stderr=None)
        base_self.result.update({'status':'failed_or_unqualified','normal_quit_sent':False})
        return base_self.result

    def test_wrong_plan_digest_rejects_before_output_or_popen(self):
        calls=[];runner=self.runner(lambda *a,**k:calls.append((a,k)))
        with self.assertRaisesRegex(RuntimeError,'SHA256 does not match'):
            runner.run(plan_path=self.plan,plan_digest='0'*64)
        self.assertEqual(calls,[]);self.assertFalse(runner.cfg.out.exists())

    def test_plan_source_changed_before_admission_rejects_before_popen(self):
        calls=[];runner=self.runner(lambda *a,**k:calls.append((a,k)))
        changed=Path(next(iter(M.plan_summary()['all_source_pins'])))
        old=M.sha
        M.sha=lambda p:('0'*64 if Path(p).resolve()==changed.resolve() else old(p))
        try:
            with self.assertRaisesRegex(RuntimeError,'semantics/source pins differ'):
                runner.run(plan_path=self.plan,plan_digest=self.plan_sha)
        finally:M.sha=old
        self.assertEqual(calls,[]);self.assertFalse(runner.cfg.out.exists())

    def test_source_change_after_admission_rejects_inside_popen_wrapper(self):
        calls=[];runner=self.runner(lambda *a,**k:calls.append((a,k)))
        flag={'changed':False};target=Path(next(iter(M.plan_summary()['all_source_pins'])))
        old=M.sha
        def simulated_change(p):
            if flag['changed'] and Path(p).resolve()==target.resolve():return '0'*64
            return old(p)
        M.sha=simulated_change
        def flip_after_admission():flag['changed']=True
        install_fake_preflight(flip_after_admission)
        M.AWPControlV4._post_census=lambda self,normal_exit:{'pass':True,'attempts':[]}
        M.base.DeagleControl.run=lambda base_self:self.fake_base_run(base_self)
        try:
            with self.assertRaisesRegex(RuntimeError,'source pin changed immediately-before-Popen'):
                runner.run(plan_path=self.plan,plan_digest=self.plan_sha)
        finally:M.sha=old
        self.assertEqual(calls,[])
        self.assertTrue(runner.cfg.out.exists())

    def test_valid_plan_reaches_owned_popen_wrapper(self):
        calls=[];runner=self.runner(lambda *a,**k:calls.append((a,k)) or object())
        install_fake_preflight()
        M.AWPControlV4._post_census=lambda self,normal_exit:{'pass':True,'attempts':[]}
        M.base.DeagleControl.run=lambda base_self:self.fake_base_run(base_self)
        result=runner.run(plan_path=self.plan,plan_digest=self.plan_sha)
        self.assertEqual(len(calls),1)
        self.assertIn('+echo',calls[0][0][0])
        self.assertEqual(result['execution_plan_admission']['sha256'],self.plan_sha)

    def test_source_change_before_give_blocks_netcon_dispatch(self):
        runner=self.runner(lambda *a,**k:None)
        runner.admit_plan(self.plan,self.plan_sha)
        target=Path(next(iter(M.plan_summary()['all_source_pins'])))
        old=M.sha;M.sha=lambda p:('0'*64 if Path(p).resolve()==target.resolve() else old(p))
        calls=[];base_send=M.base.DeagleControl._send
        M.base.DeagleControl._send=lambda *a,**k:calls.append((a,k))
        try:
            with self.assertRaisesRegex(RuntimeError,'source pin changed before-give-awp'):
                runner._send('give weapon_awp','give-awp')
        finally:M.sha=old;M.base.DeagleControl._send=base_send
        self.assertEqual(calls,[])

    def test_source_change_before_slot3_blocks_netcon_dispatch(self):
        runner=self.runner(lambda *a,**k:None)
        runner.admit_plan(self.plan,self.plan_sha)
        target=Path(next(iter(M.plan_summary()['all_source_pins'])));old=M.sha
        M.sha=lambda p:('0'*64 if Path(p).resolve()==target.resolve() else old(p))
        calls=[];base_send=M.base.DeagleControl._send
        M.base.DeagleControl._send=lambda *a,**k:calls.append((a,k))
        try:
            with self.assertRaisesRegex(RuntimeError,'source pin changed before-select-ct-knife'):
                runner._send('slot3','select-ct-knife')
        finally:M.sha=old;M.base.DeagleControl._send=base_send
        self.assertEqual(calls,[])

    def test_source_drift_never_blocks_record_stop_or_normal_quit(self):
        runner=self.runner(lambda *a,**k:None)
        runner.admit_plan(self.plan,self.plan_sha)
        target=Path(next(iter(M.plan_summary()['all_source_pins'])));old=M.sha
        M.sha=lambda p:('0'*64 if Path(p).resolve()==target.resolve() else old(p))
        calls=[];base_send=M.base.DeagleControl._send
        M.base.DeagleControl._send=lambda self,command,name,wait=0.0:calls.append(name) or 'cleanup-dispatched'
        try:
            self.assertEqual(runner._send('tv_stoprecord','record-stop'),'cleanup-dispatched')
            self.assertEqual(runner._send('quit','normal-quit'),'cleanup-dispatched')
        finally:M.sha=old;M.base.DeagleControl._send=base_send
        self.assertEqual(calls,['record-stop','normal-quit'])

class PowerShell7AdmissionTests(unittest.TestCase):
    def test_plan_pins_verified_absolute_powershell_executable(self):
        plan=M.plan_summary()
        key=str(M.POWERSHELL_EXE.resolve())
        self.assertEqual(plan['powershell_executable'],{'path':key,'sha256':M.POWERSHELL_SHA})
        self.assertEqual(plan['all_source_pins'][key],M.POWERSHELL_SHA)

    def test_census_uses_absolute_ps7_with_explicit_bypass(self):
        calls=[];old_run=M.subprocess.run
        def fake_run(argv,**kwargs):
            calls.append(argv)
            out=Path(argv[argv.index('-Output')+1])
            out.write_text(json.dumps(good_census()),encoding='utf-8')
            return type('Completed',(),{'returncode':0,'stdout':'','stderr':''})()
        M.subprocess.run=fake_run
        try:
            out=TEST_ROOT/'ps7-census-fixture.json'
            data,code=M.census(out)
        finally:
            M.subprocess.run=old_run
        self.assertEqual(code,0);self.assertEqual(data['schema'],'conversion-lane-read-only-census.14188.v2')
        argv=calls[0]
        self.assertEqual(argv[0],str(M.POWERSHELL_EXE))
        self.assertEqual(argv[1:6],['-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass'])
        self.assertIn('-File',argv);self.assertNotIn('powershell.exe',argv[0].lower())
        out.unlink()

    def test_renamed_path_scan_uses_absolute_ps7_and_returns_exact_rows(self):
        calls=[];old_run=M.subprocess.run
        def fake_run(argv,**kwargs):
            calls.append(argv)
            return type('Completed',(),{'returncode':0,'stdout':'[]','stderr':''})()
        M.subprocess.run=fake_run
        try:rows=M.renamed_material_paths()
        finally:M.subprocess.run=old_run
        self.assertEqual(rows,[])
        argv=calls[0]
        self.assertEqual(argv[0],str(M.POWERSHELL_EXE))
        self.assertEqual(argv[1:6],['-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass'])
        self.assertIn('-Command',argv)

    def test_modified_ps7_input_rejected_before_any_spawn(self):
        temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
        try:
            root=Path(temp.name);plan,pin=save_plan(root);calls=[]
            runner=M.AWPControlV4(M.base.Config(M.base.CS2_EXE,root/'out'),popen=lambda *a,**k:calls.append(a))
            old_sha=M.sha
            M.sha=lambda p:('0'*64 if Path(p).resolve()==M.POWERSHELL_EXE.resolve() else old_sha(p))
            try:
                with self.assertRaisesRegex(RuntimeError,'PowerShell 7 executable changed'):
                    runner.run(plan_path=plan,plan_digest=pin)
            finally:M.sha=old_sha
            self.assertEqual(calls,[]);self.assertFalse((root/'out').exists())
        finally:temp.cleanup()

    def test_ps7_source_changed_after_admission_rejected_before_popen(self):
        temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
        try:
            root=Path(temp.name);plan,pin=save_plan(root);calls=[]
            runner=M.AWPControlV4(M.base.Config(M.base.CS2_EXE,root/'out'),popen=lambda *a,**k:calls.append(a))
            changed={'value':False};old_sha=M.sha
            def simulated_sha(path):
                if changed['value'] and Path(path).resolve()==M.POWERSHELL_EXE.resolve():return '0'*64
                return old_sha(path)
            M.sha=simulated_sha
            def flip_after_preflight():changed['value']=True
            install_fake_preflight(flip_after_preflight)
            M.AWPControlV4._post_census=lambda self,normal_exit:{'pass':True,'attempts':[]}
            def fake_base_run(base_self):
                base_self.cfg.out.mkdir(parents=True)
                base_self.popen(['synthetic-no-native'],cwd='.',stdin=None,stdout=None,stderr=None)
                return {'status':'failed_or_unqualified'}
            M.base.DeagleControl.run=fake_base_run
            try:
                with self.assertRaisesRegex(RuntimeError,'source pin changed immediately-before-Popen'):
                    runner.run(plan_path=plan,plan_digest=pin)
            finally:M.sha=old_sha
            self.assertEqual(calls,[])
        finally:temp.cleanup()

if __name__=='__main__':unittest.main(verbosity=2)
