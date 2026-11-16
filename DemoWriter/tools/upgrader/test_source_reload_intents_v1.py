import unittest

from .source_reload_intents_v1 import reload_edges,merge_reload_intents,recorded_reload_observations


class SourceReloadIntentsTests(unittest.TestCase):
    def test_automatic_reload_comes_from_original_flag_without_modern_state_or_event(self):
        samples=[dict(tick=100+i,source=dict(m_bInReload=state))
                 for i,state in enumerate((False,False,True,True,False,True))]
        actions,inferred=merge_reload_intents({100:'fire',105:'reload'},reload_edges(samples))
        self.assertEqual(actions,{100:'fire',102:'reload',105:'reload'})
        self.assertEqual([r['tick'] for r in inferred],[102])
        self.assertFalse(inferred[0]['original_event_required'])

    def test_an_already_reloading_opening_does_not_invent_a_start_tick(self):
        self.assertEqual(reload_edges([dict(tick=1,source=dict(m_bInReload=True))]),[])

    def test_gaps_and_simultaneous_fire_do_not_guess_an_edge_order(self):
        samples=[dict(tick=1,source=dict(m_bInReload=False)),dict(tick=3,source=dict(m_bInReload=True))]
        with self.assertRaises(ValueError):reload_edges(samples)
        with self.assertRaises(ValueError):merge_reload_intents({3:'fire'},[dict(tick=3)])

    def test_recorded_packet_gaps_are_reported_without_an_invented_reload_tick(self):
        samples=[dict(tick=tick,source=dict(m_bInReload=state))
                 for tick,state in ((1,False),(2,True),(4,True),(5,False),(7,True))]
        result=recorded_reload_observations(samples)
        self.assertEqual([e['tick'] for e in result['starts']],[2])
        self.assertEqual(len(result['snapshot_gaps']),2)
        self.assertTrue(result['snapshot_gaps'][-1]['unobserved_reload_start'])


if __name__=='__main__':unittest.main()
