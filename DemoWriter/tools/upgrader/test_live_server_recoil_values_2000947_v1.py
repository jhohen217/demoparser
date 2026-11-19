import unittest
from .live_server_recoil_values_2000947_v1 import evaluate

def sample():
    return dict(eye_angles=[5.,20.,0.],server_recoil=dict(global_tick=100,global_fraction=.25,owner_world=0,damage_bypass_raw=0,
        rules=dict(total_paused_ticks=10,pause_start_tick=0,game_paused=False),
        predictable=dict(angle=[0.,0.,0.],velocity=[0.,0.,0.],time=dict(tick=90,fraction=.25)),
        unpredictable=dict(angle=[0.,0.,0.],time=dict(tick=90,fraction=0.))))

class LiveServerClock(unittest.TestCase):
    def test_world_zero_pause_accounting_and_server_one_tick_advance(self):
        row=sample();got=evaluate(row);self.assertEqual(got['evaluation_time'],dict(tick=91,fraction=.25));self.assertEqual((got['pitch'],got['yaw']),(5.,20.))
        row['server_recoil']['rules'].update(game_paused=True,pause_start_tick=95)
        self.assertEqual(evaluate(row)['evaluation_time'],dict(tick=86,fraction=.25))
    def test_nonzero_world_and_absent_rules_do_not_subtract_pause_ticks(self):
        for world,rules in [(2,sample()['server_recoil']['rules']),(0,None)]:
            row=sample();row['server_recoil'].update(owner_world=world,rules=rules)
            self.assertEqual(evaluate(row)['evaluation_time'],dict(tick=101,fraction=.25))
    def test_damage_bypass_avoids_recoil_evaluation(self):
        row=sample();row['server_recoil'].update(damage_bypass_raw=1,predictable={},unpredictable={})
        self.assertEqual(evaluate(row)['punch']['angle'],[0.,0.,0.])
    def test_clock_and_wrapping_domain_are_not_silently_corrected(self):
        row=sample();row['server_recoil']['global_fraction']=float('nan')
        with self.assertRaises(ValueError):evaluate(row)
        row=sample();row['eye_angles'][1]=181.
        with self.assertRaises(ValueError):evaluate(row)

if __name__=='__main__':unittest.main()
