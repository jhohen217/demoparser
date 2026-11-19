import unittest
from .source_ground_intents_v1 import GroundIntents


class SourceGroundIntentTests(unittest.TestCase):
    def points(self):
        return [[i,i,0 if 50<=i<97 else 1,16777215 if 50<=i<97 else 16384,100,0]for i in range(151)]

    def test_recent_landing_uses_original_tick_and_fraction(self):
        value=GroundIntents(self.points(),42).at_server_tick(101.25)
        self.assertEqual(value['context'],'landing_recovery')
        self.assertEqual(value['landing_age_server_ticks'],4.25)
        self.assertFalse(value['measured_bones_used'])

    def test_airborne_and_settled_are_distinct(self):
        model=GroundIntents(self.points(),42)
        self.assertEqual(model.at_packet(55)['context'],'airborne')
        self.assertEqual(model.at_packet(145)['context'],'settled_grounded')

    def test_unobserved_opening_history_is_not_invented(self):
        self.assertEqual(GroundIntents(self.points(),42).at_packet(20)['reason'],'opening_history_not_observed')

    def test_publication_gaps_are_not_settled_ground(self):
        points=[p for p in self.points()if not 120<=p[0]<125]
        self.assertEqual(GroundIntents(points,42).at_packet(145)['reason'],'recent_source_publication_gap')

    def test_hurt_history_remains_explicitly_unqualified(self):
        points=self.points()
        for p in points[130:]:p[4]=90
        self.assertEqual(GroundIntents(points,42).at_packet(145)['reason'],'recent_health_or_life_change')

    def test_nonliving_and_unknown_future_are_not_grounded(self):
        points=self.points();points[150][4:]=[0,1];model=GroundIntents(points,42)
        self.assertEqual(model.at_packet(150)['context'],'nonliving')
        self.assertEqual(model.at_server_tick(155)['reason'],'outside_retained_source_time')

    def test_body_sample_uses_actual_effective_time_without_offset(self):
        sample=dict(classification='native_two_snapshot_blend',effective_time=101.25/64)
        value=GroundIntents(self.points(),42).at_body_sample(sample,1/64)
        self.assertEqual(value['landing_age_server_ticks'],4.25)
        self.assertEqual(value['source_clock_added_offset'],0)


if __name__=='__main__':unittest.main()
