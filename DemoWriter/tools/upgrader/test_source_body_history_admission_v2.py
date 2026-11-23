import json
import unittest

from .source_aim_context_transition_v1 import AimContextTransition
from .source_aim_overlay_values_v1 import AimOverlayValues
from .source_aim_values_v1 import f32
from .source_body_history_admission_v1 import HistoryAdmission as OldAdmission
from .source_body_history_admission_v2 import HistoryAdmission
from .test_source_body_history_admission_v1 import Contexts


SETTINGS = dict(hand_ik_seconds=.3, action_seconds=.4, transition_seconds=.3,
                recovery_out_seconds=.1)


def step(proof, tick, weapon):
    return proof.advance(tick, weapon=weapon, hand_enabled=True,
                         action_active=False, action_ending=False)


class ForcedGripAdmissionTests(unittest.TestCase):
    def proof(self, cls=HistoryAdmission):
        return cls(Contexts(), interval=1/64, settings=SETTINGS)

    def test_forced_switch_converges_after_incoming_blend_without_waiting_for_outgoing(self):
        proof, old = self.proof(), self.proof(OldAdmission)
        for tick in range(1, 101):
            step(proof, tick, 'knife'); step(old, tick, 'knife')
        for tick in range(101, 120):
            step(proof, tick, 'ak'); step(old, tick, 'ak')
        self.assertNotIn('grip', proof.known_at)
        step(proof, 120, 'ak'); step(old, 120, 'ak')
        self.assertEqual(proof.known_at['grip'], 120)
        self.assertTrue(proof.ready)
        self.assertNotIn('grip', old.known_at)
        self.assertEqual(proof.receipt()['grip_synchronization_witness']['start_tick'], 101)

    def test_inherited_knife_subtype_and_uncertain_initial_rifle_do_not_get_shortcut(self):
        knife, rifle = self.proof(), self.proof()
        for tick in range(1, 41):
            step(knife, tick, 'knife'); step(rifle, tick, 'ak')
        self.assertNotIn('context', knife.known_at)
        self.assertNotIn('grip', knife.known_at)
        self.assertNotIn('grip', rifle.known_at)
        self.assertIsNone(rifle.grip_sync)
        for tick in (41, 42): step(rifle, tick, 'ak')
        self.assertEqual(rifle.known_at['grip'], 42)

    def test_bound_prior_rifle_context_synchronizes_the_outgoing_knife(self):
        past = dict(category=3, type=15)
        proof = HistoryAdmission(Contexts(), interval=1/64, settings=SETTINGS, initial_context=past)
        past['type'] = 0
        for tick in range(1, 27):
            step(proof, tick, 'knife')
        self.assertTrue(proof.ready)
        self.assertEqual(proof.known_at['grip'], 20)
        self.assertEqual(proof.receipt()['possible_contexts'], [{'category': 1, 'type': 15}])
        self.assertEqual(proof.receipt()['initial_context'], {'category': 3, 'type': 15})

    def test_switch_restart_and_tick_gaps_count_only_actual_publications(self):
        proof = self.proof()
        step(proof, 1, 'knife'); step(proof, 1000, 'ak')
        self.assertEqual(proof.grip_sync['published_updates'], 1)
        for tick in range(1001, 1009): step(proof, tick, 'ak')
        step(proof, 2000, 'awp')
        self.assertEqual(proof.grip_sync['published_updates'], 1)
        self.assertEqual(proof.grip_sync['target'], dict(category=3, type=13))
        for tick in range(2001, 2019): step(proof, tick, 'awp')
        self.assertNotIn('grip', proof.known_at)
        step(proof, 2019, 'awp')
        self.assertEqual(proof.known_at['grip'], 2019)

    def test_all_256_starting_contexts_and_adversarial_previous_progress_synchronize(self):
        target = dict(category=3, type=15)
        states = []
        # The target itself is excluded by the required disjointness proof.
        for packed in range(256):
            initial = dict(category=packed//32, type=packed%32)
            if initial == target: continue
            for mode in range(4):
                for fraction in (0., .5, .999999):
                    value = AimContextTransition(transition_seconds=.3, initial_context=initial)
                    value.previous = dict(category=(packed//32+3)%8, type=(packed+11)%32)
                    value.blend.mode = mode
                    value.blend.elapsed = f32(value.duration*fraction) if mode in (1, 2) else 0.
                    states.append(value)
        for tick in range(1, 20):
            for value in states: value.step(1/64, target)
        self.assertGreater(len({json.dumps(v.snapshot(), sort_keys=True) for v in states}), 1)
        for value in states: value.step(1/64, target)
        self.assertEqual(len({json.dumps(v.snapshot(), sort_keys=True) for v in states}), 1)
        self.assertEqual(states[0].snapshot()['mode'], 3)
        self.assertEqual(states[0].snapshot()['previous'], target)
        for tick in range(21, 45):
            for value in states: value.step(1/64, target)
            self.assertEqual(len({json.dumps(v.snapshot(), sort_keys=True) for v in states}), 1)

    def test_refusal_does_not_change_witness(self):
        proof = self.proof(); step(proof, 1, 'knife'); step(proof, 2, 'ak')
        before = proof.receipt()
        with self.assertRaises(ValueError): step(proof, 2, 'ak')
        self.assertEqual(proof.receipt(), before)

    def test_complete_overlay_states_agree_when_earlier_certificate_becomes_ready(self):
        states = []
        for packed in range(256):
            initial = dict(category=packed//32, type=packed%32)
            overlay = AimOverlayValues(**SETTINGS, recovery_in_seconds=.35,
                initial_context=initial, initial_hand_enabled=False,
                initial_action_active=False, initial_recovery_active=False)
            overlay.grip.previous = dict(category=(packed//32+3)%8, type=(packed+11)%32)
            for n, blend in enumerate((overlay.hand, overlay.action, overlay.recovery, overlay.grip.blend)):
                blend.mode = (packed//(4**n))%4
                blend.elapsed = f32(blend.duration*(0., .25, .5, .999)[(packed+n)%4]) if blend.mode in (1, 2) else 0.
            states.append([initial, overlay])
        proof = self.proof()
        for tick in range(1, 125):
            weapon = 'knife' if tick <= 100 else 'ak'
            step(proof, tick, weapon)
            for state in states:
                state[0] = Contexts().get(weapon, previous=state[0])
                state[1].step(1/64, state[0], hand_enabled=True, action_active=False, action_ending=False)
            if proof.ready:
                self.assertEqual(len({json.dumps(s[1].snapshot(), sort_keys=True) for s in states}), 1, tick)
        self.assertEqual(proof.known_at['grip'], 120)


if __name__ == '__main__':
    unittest.main()
