"""Keep the measured armored contact rule limited to the observed cases."""

import unittest

from .armored_knife_contact_policy_v1 import contact_intent


class ArmoredContactTests(unittest.TestCase):
    def intent(self, item=500, damage=(55,4), cooldown=1070):
        previous = dict(m_fLastShotTime=0,m_nNextPrimaryAttackTick=900,m_nNextSecondaryAttackTick=900)
        current = dict(m_iItemDefinitionIndex=item,m_fLastShotTime=0,
                       m_nNextPrimaryAttackTick=cooldown,m_nNextSecondaryAttackTick=cooldown)
        return contact_intent(previous,current,damage=damage,primary_fire=False,server_tick=1000,
                              interval=1/64,profiles={500:None,516:None,518:None})

    def test_exact_event_and_cooldown_select_the_measured_item(self):
        for item in (500,516,518):
            with self.subTest(item=item):
                self.assertEqual(self.intent(item=item),('secondary_hit',item))

    def test_unsupported_damage_and_model_keep_the_previous_refusal(self):
        for item, damage in ((500,(55,3)),(508,(55,4))):
            with self.subTest(item=item,damage=damage):
                with self.assertRaisesRegex(ValueError,'Knife damage needs'):
                    self.intent(item=item,damage=damage)

    def test_miss_cooldown_cannot_select_the_measured_hit(self):
        with self.assertRaisesRegex(ValueError,'accepted secondary-hit cooldown'):
            self.intent(cooldown=1064)

    def test_existing_unarmored_behavior_is_preserved(self):
        self.assertEqual(self.intent(damage=(65,0)),('secondary_hit',None))
        self.assertEqual(self.intent(damage=None,cooldown=1064),('secondary_miss',None))
