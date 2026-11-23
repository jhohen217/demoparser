import unittest
from unittest.mock import Mock

from .capture_source_weapon_probes_2000948_v1 import TransitionReader, prepare_transition_reader


class FixedFrameTransitionTests(unittest.TestCase):
    def setUp(self):
        self.plan = {'transition_windows': [
            dict(start=9, pawn=15, pawn_wire=0x4000f,
                 edges=[dict(outgoing=20, incoming=21), dict(outgoing=21, incoming=22)])]}
        self.observer = Mock()
        self.observer.demo_clock.return_value = {'normalized_tick_readonly_candidate': 9}
        self.base = dict(pawn_full_handle=0x8000f, active_weapon_wire_handle=20,
                         active_weapon_full_handle=20, weapon={'entity': 200})
        self.observer.actor_once.return_value = self.base

    def replacement(self, handle, owned=True):
        return (dict(self.base, alternate_weapon=dict(full=handle, pose={'entity': handle*10})),
                dict(owned_by_pawn_when_observed=owned))

    def test_two_successive_switches_reuse_their_exact_metadata(self):
        self.observer.prime_held_switch.side_effect = [self.replacement(21), self.replacement(22)]
        cached, report = prepare_transition_reader(self.plan, [9])(self.observer, 15, 0x4000f)
        self.assertEqual(len(report), 2)
        for handle in (20, 21, 22):
            bound = dict(active_weapon_full_handle=handle, weapon_entity=handle*10)
            self.assertEqual(TransitionReader.cached_weapon_pose(cached, bound), {'entity': handle*10})
        with self.assertRaisesRegex(ValueError, 'Pre-observed weapon lifetime changed'):
            TransitionReader.cached_weapon_pose(cached, dict(active_weapon_full_handle=22, weapon_entity=230))

    def test_refuses_preloading_a_weapon_from_another_owner(self):
        self.observer.prime_held_switch.return_value = self.replacement(21, owned=False)
        with self.assertRaisesRegex(ValueError, 'Replacement weapon must already belong'):
            prepare_transition_reader(self.plan, [9])(self.observer, 15, 0x4000f)
