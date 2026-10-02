import importlib.util, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT=Path(__file__).with_name('current14188_awp_sas_control_v1.py')
spec=importlib.util.spec_from_file_location('awp_sas_control_v1',SCRIPT);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

def valid_report():
    pawn=0x12345;knife={'full_handle':0x22001,'rtti':'.?AVC_Knife@@','owner_full_handle':pawn,'item_definition_index':42,'subclass_id':294910436}
    awp={'full_handle':0x23002,'rtti':'.?AVC_WeaponAWP@@','owner_full_handle':pawn,'item_definition_index':9,'subclass_id':2473296462}
    return {'two_inventory_samples_equal':True,'selected':{'name':'LocalCT','team':3,'model':'agents/models/ctm_sas/ctm_sas.vmdl','pawn_full_handle':pawn,'active_full_handle':knife['full_handle'],'weapons':[knife,awp]}}

class AWPSASControlTests(unittest.TestCase):
    def test_default_is_prep_only_with_pinned_parent_and_reader(self):
        p=m.plan_summary();self.assertFalse(p['execution_default']);self.assertFalse(p['native_run_performed'])
        self.assertIn('give weapon_awp',p['commands']);self.assertIn('slot3',p['commands']);self.assertIn('before tv_record',p['pre_record_gate'])

    def test_exact_sas_awp_and_active_knife_inventory_passes(self):
        self.assertEqual(m.validate_inventory(valid_report())['active_knife']['item_definition_index'],42)

    def test_wrong_model_team_item_subclass_active_or_owner_fails_closed(self):
        mutations=(
            lambda r:r['selected'].update(model='agents/models/ctm_fbi/ctm_fbi.vmdl'),
            lambda r:r['selected'].update(team=2),
            lambda r:r['selected']['weapons'][1].update(item_definition_index=8),
            lambda r:r['selected']['weapons'][1].update(subclass_id=1),
            lambda r:r['selected'].update(active_full_handle=r['selected']['weapons'][1]['full_handle']),
            lambda r:r['selected']['weapons'][1].update(owner_full_handle=123),
        )
        for mutate in mutations:
            report=valid_report();mutate(report)
            with self.subTest(mutate=mutate),self.assertRaises((RuntimeError,KeyError)):m.validate_inventory(report)

    def test_pregate_and_command_order_precede_tv_record(self):
        runner=m.AWPControl.__new__(m.AWPControl);runner.result={};runner.sleep=lambda _s:None
        order=[]
        def fake_send(self,command,name,wait=0):order.append((name,command));return 'ok'
        runner._live_inventory=lambda:order.append(('inventory-gate','qualified'))
        with patch.object(m.base.DeagleControl,'_send',fake_send):runner._send('tv_record "sample"','record-start')
        self.assertEqual([x[0] for x in order],['give-awp','select-ct-knife','inventory-gate','record-start'])
        self.assertEqual(order[0][1],'give weapon_awp');self.assertEqual(order[1][1],'slot3')

    def test_inventory_failure_prevents_record_dispatch(self):
        runner=m.AWPControl.__new__(m.AWPControl);runner.result={};runner.sleep=lambda _s:None
        order=[]
        def fake_send(self,command,name,wait=0):order.append(name);return 'ok'
        def fail_gate():raise RuntimeError('inventory mismatch')
        runner._live_inventory=fail_gate
        with patch.object(m.base.DeagleControl,'_send',fake_send):
            with self.assertRaisesRegex(RuntimeError,'inventory mismatch'):runner._send('tv_record "sample"','record-start')
        self.assertEqual(order,['give-awp','select-ct-knife'])

    def test_ct_join_replaces_t_team_command(self):
        runner=m.AWPControl.__new__(m.AWPControl);runner.result={};runner._owned=lambda:None;runner.cfg=type('C',(),{'out':Path('.')})();runner.net=lambda *_:'reply';runner._save=lambda:None;runner.sleep=lambda _s:None
        with patch.object(m.base.DeagleControl,'_send',lambda self,command,name,wait=0:command):
            self.assertEqual(runner._send('jointeam 2 1','join-team'),'jointeam 3 1')

    def test_launcher_adds_exact_reader_owner_token_to_same_argv(self):
        cfg=m.base.Config(m.base.CS2_EXE,Path('C:/scratch-not-created'))
        observed=[]
        runner=m.AWPControl(cfg,popen=lambda argv,**opts:observed.append((argv,opts)) or 'fake-process')
        argv=['cs2.exe','-netconport','31441'];self.assertEqual(runner.popen(argv),'fake-process')
        self.assertEqual(argv[-2:],['+echo',runner.owner_token]);self.assertTrue(runner.owner_token.startswith('n14185_owner_'))

if __name__=='__main__':unittest.main()
