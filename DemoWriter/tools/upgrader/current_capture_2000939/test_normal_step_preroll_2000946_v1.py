import unittest
from unittest.mock import patch
from .normal_step_preroll_2000946_v1 import advance_followed


class NormalStepPrerollTests(unittest.TestCase):
    def setup_calls(self,after_step):
        sent=[];stepped=[False]
        def send(*commands):
            sent.extend(commands)
            if any(c.startswith('demo_step_tick ')for c in commands):stepped[0]=True
        def clock():return {'normalized_tick_readonly_candidate':after_step if stepped[0]else 10}
        def read(seconds):return 'Marked tick '+str(after_step if stepped[0]else 10)+' in demo'if seconds==.2 else ''
        observe=lambda:dict(mode=3,target_wire_handle=123,target_full_handle=456)
        return sent,send,read,observe,clock

    def test_normal_step_reaches_same_requested_label_without_seek_or_manual_pause(self):
        sent,send,read,observe,clock=self.setup_calls(12)
        with patch('tools.upgrader.current_capture_2000939.normal_step_preroll_2000946_v1.io.pin',return_value={'sha256':'A'*64}):
            result=advance_followed(send,read,observe,clock,start=10,target=12,mode=3,wire=123,rate=.125)
        self.assertIn('demo_step_tick 2',sent)
        self.assertFalse(any(c.startswith(('demo_goto','demo_pause'))for c in sent))
        self.assertEqual(result['target_label'],12);self.assertFalse(result['measurement_label_changed'])

    def test_an_overshoot_is_not_relabelled_or_repaired(self):
        _,send,read,observe,clock=self.setup_calls(13)
        with self.assertRaisesRegex(ValueError,'overshot'):
            advance_followed(send,read,observe,clock,start=10,target=12,mode=3,wire=123,rate=.125)


if __name__=='__main__':unittest.main()
