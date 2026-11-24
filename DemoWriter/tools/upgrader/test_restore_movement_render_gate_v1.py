import unittest
from unittest.mock import patch

from . import restore_movement_render_gate_v1 as gate


class MovementRenderGatePlanTests(unittest.TestCase):
    actor = (951, 41, 525)

    def create(self, ordinal, tick, *, checkpoint=False):
        entity, class_id, serial = self.actor
        return dict(entity=entity, class_id=class_id, serial=serial,
                    raw_decoder_class_name=gate.PAWN, kind='create_or_reenter',
                    frame_ordinal=ordinal, tick=tick, checkpoint=checkpoint)

    def plan(self, *, changed_identity=False, wrong_clock=False):
        source_rows = [self.create(10, 0), self.create(11, 0, checkpoint=True),
                       self.create(500, 3840, checkpoint=True), self.create(520, 3860)]
        receiver_rows = [dict(row) for row in source_rows]
        if changed_identity:
            receiver_rows[-1]['serial'] += 1
        entity, class_id, serial = self.actor
        witness = dict(entity=entity, class_id=class_id, serial=serial, Packet=2,
                       positive_semantics_qualified=True, checkpoint_baseline_dependent=False,
                       full_wire14=(serial << 14) | entity)
        frames = {(7, 0): 10, (13, 0): 11, (7, 2): 13, (7, 3): 14,
                  (13, 3840): 500, (7, 3860): 520}
        source_ticks = {2: 5703, 3: 5704}
        target_ticks = {2: 5703, 3: 5705} if wrong_clock else source_ticks
        with patch.object(gate, 'frame_positions', side_effect=[({}, source_ticks), (frames, target_ticks)]):
            return gate.derive_plan(source_rows, receiver_rows,
                                    {'generations': [{'first_qualified_ordinary_witness': witness}]},
                                    {'path': 'original.dem'}, {'path': 'converted.dem'})

    def test_publishes_after_observed_command_and_preserves_the_gate_on_create_copies(self):
        result = self.plan()
        self.assertEqual(set(result['ordinary']), {(14, 7, 3, self.actor)})
        self.assertEqual(set(result['creates']), {(500, 13, 3840, self.actor), (520, 7, 3860, self.actor)})
        self.assertFalse(result['checks'][11, 13, 0, self.actor])
        self.assertFalse(result['checks'][13, 7, 2, self.actor])

    def test_refuses_pawn_serial_reassignment_at_reentry(self):
        with self.assertRaisesRegex(ValueError, 'preserve the original pawn'):
            self.plan(changed_identity=True)

    def test_refuses_a_receiver_with_a_different_server_tick_at_publication(self):
        with self.assertRaisesRegex(ValueError, 'packet clocks differ'):
            self.plan(wrong_clock=True)


if __name__ == '__main__':
    unittest.main()
