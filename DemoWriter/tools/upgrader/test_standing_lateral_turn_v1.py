import unittest

from .standing_lateral_turn_v1 import PlantTurnBlend, lateral_turn_clip, west_to_east_clip


class StandingLateralTurnTests(unittest.TestCase):
    def test_west_to_east_selects_prior_speed_and_foot_event(self):
        events = {"walk_w_rifle": ((.2666, .9666),), "run_w_rifle": ((.2727, .8636),)}
        weights = {"walk_w_rifle": .72, "run_nw_rifle": .28}
        self.assertEqual(west_to_east_clip(79.99, .3, weights, events), "planted_start_e_rifle")
        self.assertEqual(west_to_east_clip(80, .1, weights, events), "planted_slow_w2e_rifle")
        self.assertEqual(west_to_east_clip(170, .4, weights, events), "planted_slow_w2e_crossleg_rifle")
        self.assertEqual(west_to_east_clip(171, .4, weights, events), "planted_w2e_crossleg_rifle")
        self.assertEqual(west_to_east_clip(171, .98, weights, events), "planted_w2e_rifle")
        self.assertEqual(west_to_east_clip(171, .4, {"run_nw_rifle": 1}, events), "planted_w2e_rifle")

    def test_plant_clock_and_fades(self):
        model = PlantTurnBlend(.10000000149011612, .20000000298023224, 13)
        duration = .53329998254776
        self.assertEqual([model.at(age, duration)["entry_weight"] for age in range(7)],
                         [40,80,120,159,199,239,None])
        self.assertEqual(model.at(12, duration),
                         {"plant_clock":24961,"entry_weight":None,"exit_weight":None})
        self.assertEqual([model.at(age,duration)["exit_weight"] for age in range(13,26)],
                         [31,62,92,120,147,171,193,212,228,240,249,254,None])
        self.assertEqual(model.at(24,duration)["plant_clock"],48002)
        self.assertIsNone(model.at(25,duration)["plant_clock"])

    def test_invalid_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            west_to_east_clip(100, 1, {}, {})
        with self.assertRaises(ValueError):
            PlantTurnBlend(.1,.2,4)
        with self.assertRaises(ValueError):
            PlantTurnBlend(.1,.2,13).at(-1,.53)

    def test_22_tick_overlap_writes_once_then_reads_for_two_labels(self):
        model = PlantTurnBlend(.10000000149011612,.20000000298023224,13)
        seconds = .53329998254776
        self.assertEqual([model.interrupted_exit(22,i,seconds) for i in range(4)], [
            {"weight":240,"plant_clock":44162},
            {"weight":249,"plant_clock":None},
            {"weight":254,"plant_clock":None},
            None,
        ])
        self.assertIsNone(model.interrupted_exit(25,0,seconds))

    def test_east_clip_bank_uses_the_east_foot_phase(self):
        events = {"walk_e_rifle":((0,.5),),"run_e_rifle":((0,.45455),)}
        self.assertEqual(lateral_turn_clip("e2w",170.25,.73,{"run_e_rifle":1},events),"planted_e2w_rifle")
        self.assertEqual(lateral_turn_clip("e2w",169.5,.4,{"run_e_rifle":1},events),"planted_slow_e2w_crossleg_rifle")


if __name__=="__main__":
    unittest.main()
