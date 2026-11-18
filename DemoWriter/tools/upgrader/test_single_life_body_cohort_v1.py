import unittest
from .build_single_life_body_cohort_v1 import selected_episode


class SingleLifeAdmissionTests(unittest.TestCase):
    def entry(self):return dict(source_phase_complete=True,living_episodes=[dict(first=1281,last=4000,already_alive_at_demo_opening=False)])

    def test_complete_post_opening_life_is_selected(self):
        self.assertEqual(selected_episode(self.entry()),(1281,4000))

    def test_multiple_lives_require_a_separate_reset_policy(self):
        value=self.entry();value['living_episodes'].insert(0,dict(first=1,last=692,already_alive_at_demo_opening=True))
        with self.assertRaisesRegex(ValueError,'multiple lives'):selected_episode(value)

    def test_opening_and_phase_gaps_are_not_silently_admitted(self):
        value=self.entry();value['source_phase_complete']=False
        with self.assertRaisesRegex(ValueError,'phase gap'):selected_episode(value)
        value=self.entry();value['living_episodes'][0]['already_alive_at_demo_opening']=True
        with self.assertRaisesRegex(ValueError,'opening'):selected_episode(value)


if __name__=='__main__':unittest.main()
