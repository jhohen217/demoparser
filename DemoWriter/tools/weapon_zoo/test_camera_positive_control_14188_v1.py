from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tools.weapon_zoo import camera_positive_control_14188_v1 as camera
from tools.weapon_zoo import run_systemic_body_native_gate_14188_v2 as gate


FIXTURE = camera.ROOT / '.scratch/systemic-body-native-gate-v1/Awp326Direct1549-reciprocal-controller-names.json'


class CameraPositiveControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.census = json.loads(FIXTURE.read_text(encoding='utf-8-sig'))
        cls.row = cls.census['after'][0]
        cls.process = cls.census['process']
        cls.selector = camera.load(camera.SELECTOR, 'camera_positive_control_test_selector')
        cls.session = SimpleNamespace(data={
            'cs2_pid': cls.process['pid'],
            'expected_process_start_utc_ticks': cls.process['created_utc_ticks'],
            'owner_token': cls.process['owner_token']})

    def test_cli_contract_never_seeks(self):
        argv = camera.camera_argv('python.exe', camera.CAMERA_CLI, 326, Path('C:/scratch/x/nsg_cam.js'))
        self.assertEqual(argv[2:7], ['326', 'side', '--port', '31402', '--timeout'])
        self.assertNotIn('--tick', argv)
        self.assertNotIn('--fixed', argv)
        with self.assertRaisesRegex(ValueError, 'pinned to pawn'):
            camera.camera_argv('python.exe', camera.CAMERA_CLI, 298, Path('C:/scratch/x/nsg_cam.js'))

    def test_ack_requires_exact_paused_rendered_target_and_finite_view(self):
        good = {'tick':1549,'paused':True,'pawn':326,'mode':'look','tracking':True,
                'view':{'x':1.0,'y':2.0,'z':3.0,'rX':4.0,'rY':5.0,'rZ':6.0},
                'acknowledgement':'ready'}
        self.assertEqual(camera.validate_ack(good), good)
        for key, bad, message in [('tick',1550,'another public tick'),
                                  ('paused',False,'not paused'),
                                  ('pawn',298,'another pawn'),
                                  ('mode','chase','requested tracked'),
                                  ('tracking',False,'requested tracked'),
                                  ('acknowledgement','armed','READY'),
                                  ('view',{'x':float('nan')},'finite six-component')]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                camera.validate_ack({**good,key:bad})

    def test_fresh_reciprocal_census_must_match_original_selection(self):
        record = {'target_index':326,'pawn_full_handle':self.row['pawn']['handle'],
                  'controller_full_handle':self.row['controller']['handle'],'name':self.row['name']}
        checked = camera.validate_identity(record, self.census, {
            'cs2_pid':self.process['pid'],
            'expected_process_start_utc_ticks':self.process['created_utc_ticks'],
            'owner_token':self.process['owner_token']}, self.selector)
        self.assertEqual(checked['pawn']['handle'],22577478)
        self.assertEqual(checked['controller']['handle'],11665420)
        wrong = json.loads(json.dumps(self.census))
        wrong['after'][0]['pawn']['handle'] += 0x8000
        wrong['before'] = wrong['after']
        with self.assertRaisesRegex(ValueError, 'Exact target pawn handle differs|Fresh post-camera|reciprocal handles'):
            camera.validate_identity(record, wrong, {
                'cs2_pid':self.process['pid'],
                'expected_process_start_utc_ticks':self.process['created_utc_ticks'],
                'owner_token':self.process['owner_token']}, self.selector)

    def test_actual_capture_adapter_records_ack_then_rechecks_names_and_tick(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            record = {'target_index':326,'pawn_full_handle':self.row['pawn']['handle'],
                      'controller_full_handle':self.row['controller']['handle'],'name':self.row['name']}
            ack = {'tick':1549,'paused':True,'pawn':326,'mode':'look','tracking':True,
                   'view':{'x':100.0,'y':200.0,'z':300.0,'rX':0.0,'rY':90.0,'rZ':0.0},
                   'acknowledgement':'ready','script_loaded':True,'elapsed_ms':3}
            calls = []
            def fake_run(argv, **kwargs):
                calls.append(argv)
                if Path(argv[1]) == camera.CAMERA_CLI:
                    stage = Path(argv[argv.index('--stage') + 1])
                    stage.write_bytes(camera.CAMERA_JS.read_bytes())
                    return SimpleNamespace(returncode=0,stdout=json.dumps(ack),stderr='')
                out_path = Path(argv[argv.index('--output') + 1])
                out_path.write_text(json.dumps(self.census), encoding='utf-8')
                return SimpleNamespace(returncode=0,stdout='{}',stderr='')
            sess = SimpleNamespace(data={
                'cs2_pid':self.process['pid'],
                'expected_process_start_utc_ticks':self.process['created_utc_ticks'],
                'owner_token':self.process['owner_token']}, assert_owned=Mock())
            ticks = []
            def exact_tick(nc, tick):
                ticks.append(tick)
                return {'stable_exact':True,'demo_tick_reads':[tick,tick]}
            answer = camera.run_after_selector(nc=object(),tick=1549,target=326,sess=sess,out=out,
                record=record,exact_tick=exact_tick,selector_module=self.selector,run=fake_run)
            self.assertEqual(len(calls),2)
            self.assertNotIn('--tick',calls[0])
            self.assertEqual(calls[0][2:7],['326','side','--port','31402','--timeout'])
            self.assertEqual(ticks,[1549,1549,1549])
            self.assertEqual(sess.assert_owned.call_count,4)
            proof=answer['camera_positive_control']
            self.assertTrue(proof['camera_callback_acknowledged'])
            self.assertFalse(proof['camera_callback_proves_mesh_visibility'])
            self.assertFalse(proof['acceptance'])
            self.assertTrue(Path(proof['invocation']).is_file())
            self.assertTrue(Path(proof['post_camera_name_census']).is_file())

    def test_selector_wrapper_only_targets_exact_tick_and_actor(self):
        class FakeSelector:
            __file__ = str(camera.SELECTOR)
            def select(self, *args, **kwargs):
                return {'target_index':args[2],'pawn_full_handle':22577478,
                        'controller_full_handle':11665420,'name':'Srb-011'}
        base=SimpleNamespace(NAMED_SELECTOR=FakeSelector(),write=lambda path,value:None)
        camera.install(base,subprocess_run=Mock())
        wrapped=base.NAMED_SELECTOR.select
        self.assertTrue(getattr(wrapped,'_camera_positive_control_v1',False))
        self.assertEqual(wrapped._camera_positive_control_original.__name__,'select')

    def test_actual_gate_runtime_loader_installs_wrapper_on_v20_selector(self):
        old_prepare, old_install = gate.prepare, gate.install_runtime
        v1, v2, startup, _, manifest_v3 = gate.modules()
        original_load = v1.load_base
        original_v1_prepare = v1.prepare
        camera.install_gate(gate)
        try:
            saved_load, saved_prepare = gate.install_runtime(v1, v2, startup, manifest_v3)
            base, _verifier, *_ = v1.load_base('v20')
            self.assertTrue(getattr(base.NAMED_SELECTOR.select, '_camera_positive_control_v1', False))
            self.assertEqual(base.READER.resolve(), gate.WORLD.resolve())
            self.assertTrue(getattr(base.write, '_camera_positive_control_v1', False))
            v1.load_base, v1.prepare = saved_load, saved_prepare
        finally:
            v1.load_base, v1.prepare = original_load, original_v1_prepare
            gate.prepare, gate.install_runtime = old_prepare, old_install

    def test_plan_enrichment_pins_camera_inputs_and_never_claims_visibility(self):
        result=camera.enrich_plan({'pins':{},'acceptance':False})
        self.assertEqual(camera.enrich_plan(result),result)
        control=result['camera_positive_control']
        self.assertEqual((control['target_index'],control['public_tick'],control['port']),(326,1549,31402))
        self.assertFalse(control['camera_callback_proves_mesh_visibility'])
        self.assertFalse(control['physical_acceptance'])
        self.assertTrue(result['HLAE_API_called'])
        self.assertFalse(result['metric_HLAE_API_scope']['metric_HLAE_API_called'])
        for path in [camera.CAMERA_CLI,camera.CAMERA_JS,camera.NAMES,camera.SELECTOR,Path(__import__('sys').executable)]:
            self.assertEqual(result['pins'][str(path.resolve())],camera.sha(path))

    def test_actual_run_receipt_scope_tracks_camera_invocation_and_ack_separately(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td); path=out/'attachment-validation-receipt.json'
            value={'schema':'named-weapon-attachment-run.14188.v20'}
            camera.propagate_run_api_scope(path,value)
            self.assertFalse(value['HLAE_API_called'])
            self.assertFalse(value['HLAE_API_call_scope']['camera_callback_acknowledged'])
            probe=out/'camera-positive-control-1549-326';probe.mkdir()
            (probe/'camera-invocation.json').write_text('{}',encoding='utf-8')
            camera.propagate_run_api_scope(path,value)
            self.assertTrue(value['HLAE_API_called'])
            self.assertFalse(value['HLAE_API_call_scope']['camera_callback_acknowledged'])
            (probe/'receipt.json').write_text('{}',encoding='utf-8')
            camera.propagate_run_api_scope(path,value)
            self.assertTrue(value['HLAE_API_call_scope']['camera_callback_acknowledged'])
            self.assertFalse(value['HLAE_API_call_scope']['camera_callback_proves_mesh_visibility'])


if __name__ == '__main__':
    unittest.main()
