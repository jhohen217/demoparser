import unittest
from unittest.mock import patch

from . import normal_step_preroll_2000947_v4 as control


class PrerollPauseBarrierTests(unittest.TestCase):
    def test_start_is_explicitly_paused_and_verified_twice(self):
        commands=[]
        replies=iter(['', 'Marked tick 1965 in demo', 'Marked tick 1965 in demo'])
        result=control.paused_start(lambda *args:commands.extend(args),lambda seconds:next(replies),
            lambda:dict(normalized_tick_readonly_candidate=1965),lambda:dict(mode=2,target_wire_handle=99),
            start=1965,mode=2,wire=99)
        self.assertEqual(commands,['demo_pause','demo_marktick','demo_marktick'])
        self.assertTrue(result['stable'])

    def test_a_moving_start_is_refused_without_changing_label(self):
        commands=[]
        clocks=iter([1965,1966,1966])
        with self.assertRaises(ValueError):
            control.paused_start(lambda *args:commands.extend(args),lambda seconds:'Marked tick 1965 in demo',
                lambda:dict(normalized_tick_readonly_candidate=next(clocks)),lambda:dict(mode=2,target_wire_handle=99),
                start=1965,mode=2,wire=99)
        self.assertNotIn('demo_step_tick', ' '.join(commands))

    def test_exact_two_tick_ending_refusal_is_preserved(self):
        with patch.object(control,'paused_start',return_value=dict(stable=True)),patch.object(control,'step',side_effect=ValueError('overshot')):
            with self.assertRaisesRegex(ValueError,'overshot'):
                control.advance_followed(None,None,None,None,start=1965,target=1967,mode=2,wire=99,rate=.125)

    def test_ported_exception_reaches_shared_hosts_bounded_reacquisition(self):
        witness=dict(start=1965,target=1967,actual=1968)
        with patch.object(control,'paused_start',return_value=dict(stable=True)),patch.object(control,'step',side_effect=control.StepTargetMismatch(witness)):
            with self.assertRaises(control.HostTargetMismatch) as result:
                control.advance_followed(None,None,None,None,start=1965,target=1967,mode=2,wire=99,rate=.125)
        self.assertEqual(result.exception.witness,witness)


if __name__=='__main__':
    unittest.main()
