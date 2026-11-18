import itertools
import unittest
from unittest.mock import Mock, patch

from . import running_knife_seam_control_2000945_v1 as control
from .capture_mp9_native_control_2000943_v1 import main as capture


class MatchingRigAdmissionTests(unittest.TestCase):
    def test_model_setup_cannot_mutate_an_existing_recording_baseline(self):
        with patch.object(control,'exchange')as console,self.assertRaisesRegex(ValueError,'must precede recording'):
            control.prepare_agent(Mock(),Mock(),Mock(),dict(recording_command_path='existing'),Mock())
        console.assert_not_called()

    def test_recording_mode_and_slot_limits_refuse_before_launch(self):
        for values in [dict(maxplayers=True),dict(maxplayers=0),dict(maxplayers=65),dict(recording_kind='unknown')]:
            with self.subTest(values=values),patch('subprocess.Popen')as launch,self.assertRaises(ValueError):
                capture([],**values)
            launch.assert_not_called()

    def test_recording_must_retain_the_prepared_agent(self):
        observer=Mock();observer.local_player.return_value=dict(pawn_index=421,pawn_wire_handle=123)
        observer.actor_once.return_value=dict(pawn=dict(model_name='agents/models/tm_phoenix/tm_phoenix.vmdl'))
        report=dict(running_knife_control=dict(prepared_before_recording=True,fps_controls=[],windows=[],
                    model_setup=dict(requested='agents/models/tm_balkan/tm_balkan_variantg.vmdl')))
        with patch.object(control,'apply'),patch.object(control,'restore'),\
                self.assertRaisesRegex(ValueError,'did not retain the prepared Balkan model'):
            control.run(observer,Mock(),Mock(),report,Mock())
        self.assertEqual(report['running_knife_control']['windows'],[])
        self.assertTrue(report['running_knife_control']['settings_restored'])

    def test_unsuccessful_agent_change_cannot_produce_a_motion_reference(self):
        observer = Mock()
        observer.local_player.return_value = dict(pawn_index=421, pawn_wire_handle=123)
        observer.bound_actor.return_value = dict(pawn_entity=1000)
        observer.field.return_value = 16
        observer.actor_once.return_value = dict(pawn=dict(model_name='agents/models/tm_phoenix/tm_phoenix.vmdl'))
        report = {}

        def apply(send, read, fps, obligations):
            obligations.append(dict(restored=False))

        def restore(send, read, obligations):
            for record in obligations:
                record['restored'] = True

        with patch.object(control, 'number', return_value=2), \
                patch.object(control, 'exchange', return_value=''), \
                patch.object(control, 'apply', side_effect=apply), \
                patch.object(control, 'restore', side_effect=restore), \
                patch.object(control.time, 'monotonic', side_effect=itertools.count()), \
                self.assertRaisesRegex(ValueError, 'Matching Balkan agent model was not observed'):
            control.prepare_agent(observer, Mock(), Mock(), report, Mock())
        self.assertEqual(report['running_knife_control']['windows'], [])
        self.assertTrue(report['running_knife_control']['settings_restored'])


if __name__ == '__main__':
    unittest.main()
