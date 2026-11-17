import unittest

from .source_c4_intents_v1 import c4_intent


class SourceC4IntentTests(unittest.TestCase):
    def test_one_arming_edge_starts_one_plant_and_cancellation_is_explicit(self):
        idle=dict(m_bStartedArming=False,m_fArmedTime=0)
        plant=dict(m_bStartedArming=True,m_fArmedTime=20)
        self.assertEqual(c4_intent(idle,plant),'c4_plant')
        self.assertIsNone(c4_intent(plant,plant))
        cancelled=dict(m_bStartedArming=False,m_fArmedTime=20)
        self.assertEqual(c4_intent(plant,cancelled),'c4_abort')
        self.assertEqual(c4_intent(cancelled,dict(plant,m_fArmedTime=25)),'c4_plant')

    def test_unknown_arming_and_changing_ongoing_completion_are_not_fabricated_actions(self):
        plant=dict(m_bStartedArming=True,m_fArmedTime=20)
        for before,after in (({},plant),(dict(plant,m_bStartedArming=False),dict(plant,m_fArmedTime=0)),
            (plant,dict(plant,m_fArmedTime=21)),(plant,dict(plant,m_fArmedTime=float('nan')))):
            with self.assertRaises(ValueError):c4_intent(before,after)


if __name__=='__main__':unittest.main()
