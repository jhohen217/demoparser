import unittest

from .source_grenade_intents_v1 import grenade_intent


def state(pin=False,time=0,strength=1):
    return dict(m_bPinPulled=pin,m_fThrowTime=time,m_flThrowStrength=strength)


class SourceGrenadeIntentTests(unittest.TestCase):
    def test_held_pin_is_one_charge_and_strength_can_change_without_restarting_it(self):
        self.assertEqual(grenade_intent(state(),state(True)),'grenade_charge')
        self.assertIsNone(grenade_intent(state(True),state(True,strength=.5)))

    def test_release_starts_the_throw_and_projectile_emission_does_not_restart_it(self):
        self.assertEqual(grenade_intent(state(True),state(time=20.1)),'grenade_throw')
        self.assertIsNone(grenade_intent(state(time=20.1),state(time=0)))
        self.assertIsNone(grenade_intent(state(time=20.1),state(time=20.1)))

    def test_cancellation_or_unknown_operands_are_not_a_fabricated_throw(self):
        for before,after in ((state(True),state()),(state(),state(True,time=20)),
                             (state(),state(strength=1.1)),(state(),dict(m_fThrowTime=0))):
            with self.assertRaises(ValueError):grenade_intent(before,after)


if __name__=='__main__':unittest.main()
