"""Execute actual V4 using frozen external-effect fixtures. No native control."""
import types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;p=HERE/'test_named_weapon_attachment_14188_v1.py'
t=p.read_text().replace('run_named_weapon_attachment_14188_v1.py','run_named_weapon_attachment_14188_v4.py')
needle=";plan={'output':str(out)"
assert t.count(needle)==1
t=t.replace(needle,";sample.update(geometry_key='PhoenixPush',weapon_model=wp['model'])"+needle)
t=t.replace("'samples':[sample]","'samples':[dict(sample,label='control'+str(t),seek=t,steps=[],tick=t) for t in (1549,1550,1551)]")
needle="            hook=td/'hook.jsonl';log=td/'hook.log';helper="
assert t.count(needle)==1
t=t.replace(needle,"            def seek(n,t):\n                nonlocal tick\n                tick=t;events.append(('seek',t))\n"+needle)
t=t.replace("seek_paused_tick=lambda n,t:events.append(('seek',t))","seek_paused_tick=seek")
module=types.ModuleType('attachment_four_actual_effect_fixture');module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__)
class Flow(unittest.TestCase):
    def test_three_ticks_two_repeats_actual_production_calibration_and_closure(self):
        r,e,ex=module.Tests().run_flow();self.assertIsNone(ex,repr(ex));self.assertEqual(r['schema'],'named-weapon-attachment-run.14188.v4');self.assertEqual(len(r['measurements']),6);self.assertEqual(r['local_binding_calibration']['references'][0]['public_ticks'],[1549,1550,1551]);self.assertTrue(r['measurement_complete']);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0);self.assertEqual(len([x for x in e if type(x) is list and 'snapshot' in x]),18)
    def test_actual_cursor_change_fails_but_gracefully_closes(self):
        r,e,ex=module.Tests().run_flow(move=True);self.assertIsInstance(ex,ValueError);self.assertIn('cursor changed',r['failure']['message']);self.assertTrue(r['closed']);self.assertNotIn('local_binding_calibration',r)
    def test_actual_missing_named_api_fails_no_dummy_fallback_and_closes(self):
        r,e,ex=module.Tests().run_flow(missing_api=True);self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertNotIn('local_binding_calibration',r)
    def test_actual_callback_loss_fails_and_closes(self):
        r,e,ex=module.Tests().run_flow(loss=True);self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertNotIn('local_binding_calibration',r)
    def test_actual_finish_failure_retains_original_normal_exit_observation_without_closed(self):
        r,e,ex=module.Tests().run_flow(finish_fail=True);self.assertIsInstance(ex,ValueError);self.assertFalse(r['closed']);self.assertEqual(r['owned_exit_code'],0);self.assertIn('separate exact-absence',r['cleanup_failure']['message'])
if __name__=='__main__':unittest.main(verbosity=2)
