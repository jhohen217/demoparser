import unittest
from .derive_agent_control_v2 import model_schedule
from .test_derive_agent_control_v1 import DerivedControlAdmission


class CheckpointModelAdmission(unittest.TestCase):
    def test_checkpoint_packet_and_snapshot_are_one_replacement(self):
        row=DerivedControlAdmission().row();local=dict(pawn_index=421,pawn_wire_handle=(213<<14)|421)
        packet=dict(row,tick=3841,checkpoint_create_at_tick=True)
        snapshot=dict(packet,record_kind='effective_create_snapshot')
        schedule=model_schedule(dict(matches=[snapshot,row,packet]),local)
        self.assertEqual([w['tick']for w in schedule['writes']],[519,3841])
        self.assertEqual(len(schedule['writes']),2)
        with self.assertRaisesRegex(ValueError,'exact packet'):
            model_schedule(dict(matches=[row,snapshot]),local)
        with self.assertRaisesRegex(ValueError,'Duplicate packet'):
            model_schedule(dict(matches=[row,row]),local)
        with self.assertRaises(ValueError):
            model_schedule(dict(matches=[row,dict(packet,serial=214)]),local)


if __name__=='__main__':unittest.main()
