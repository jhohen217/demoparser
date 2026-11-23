import unittest

from .publish_current_body_timeline_v1 import FIELDS, actor_writes


class CurrentBodyCreateCopies(unittest.TestCase):
    def test_same_label_matching_creates_share_one_schedule(self):
        ordinary, checkpoint, args = self.inputs()
        self.assertEqual(list(actor_writes([ordinary, checkpoint], *args, compact_vectors=True)),
                         list(actor_writes([ordinary], *args, compact_vectors=True)))

    def test_same_label_creates_with_different_context_are_refused(self):
        ordinary, checkpoint, args = self.inputs()
        checkpoint['context_iteration'] += 1
        with self.assertRaisesRegex(ValueError, 'Same-label body creates'):
            list(actor_writes([ordinary, checkpoint], *args, compact_vectors=True))

    @staticmethod
    def inputs():
        ordinary = dict(label=0, packet_role='ordinary', server_tick=5701, active_slot=1,
                        topology='01', payload=(5701).to_bytes(4, 'little').hex(), recipe_version=2,
                        graph_iteration=1, context_iteration=2, active_weapon=435)
        checkpoint = dict(ordinary, packet_role='checkpoint')
        paths = {name: [12, index] for index, name in enumerate(FIELDS)}
        sites = {(77, 9, 0, 'ordinary'), (77, 9, 0, 'checkpoint')}
        return ordinary, checkpoint, (77, 9, 41, paths, 123, True, sites, [0])
