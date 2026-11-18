import itertools
import unittest
from unittest.mock import Mock, patch

from . import running_knife_seam_control_2000945_v1 as control


class MatchingRigAdmissionTests(unittest.TestCase):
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
            control.run(observer, Mock(), Mock(), report, Mock())
        self.assertEqual(report['running_knife_control']['windows'], [])
        self.assertTrue(report['running_knife_control']['settings_restored'])


if __name__ == '__main__':
    unittest.main()
