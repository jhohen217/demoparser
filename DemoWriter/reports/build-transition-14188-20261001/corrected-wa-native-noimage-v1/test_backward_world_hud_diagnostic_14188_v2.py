import importlib.util,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
def load(p):
    s=importlib.util.spec_from_file_location('backward_diag',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load(HERE/'run_backward_world_hud_diagnostic_14188_v2.py')
class NC:
    def __init__(self):self.tick=2
    def stable_tick(self,n,timeout):return self.tick
    def command(self,*a,**k):raise AssertionError('No step/replay command may be sent by schedule')
class Tests(unittest.TestCase):
    def run_flow(self,wrong=None):
        nc=NC();seen=[];shots=[];receipt={};sess=types.SimpleNamespace(assert_owned=lambda:None)
        def seek(nc,tick):
            nc.tick=tick;seen.append(tick);return {'readbacks':[tick,tick] if wrong!=tick else [tick+1,tick]}
        plan={'diagnostic_schedule':[{'anchor':7750,'tick':t,'target':i} for t in [1549,1557,145,146] for i in [298,381]]}
        def select(nc,tick,target,owned,observe):self.assertEqual(nc.tick,tick);return {'tick':tick,'target':target}
        m.collect_backward_schedule(nc,types.SimpleNamespace(seek_paused_tick=seek),sess,plan,receipt,select,lambda *a:None,lambda t,i,l:shots.append((t,i)))
        return seen,shots,receipt
    def test_exact_eight_independent_backward_seeks(self):
        seen,shots,r=self.run_flow();self.assertEqual(seen,[x for t in [1549,1557,145,146] for i in [298,381] for x in [7750,t]])
        self.assertEqual(shots,[(t,i) for t in [1549,1557,145,146] for i in [298,381]]);self.assertEqual(len(r['backward_seek_receipts']),16)
    def test_wrong_anchor_refuses(self):
        with self.assertRaisesRegex(ValueError,'anchor arrival'):self.run_flow(7750)
    def test_wrong_target_refuses(self):
        with self.assertRaisesRegex(ValueError,'measurement arrival'):self.run_flow(145)
    def fixture(self):
        w={'identity':{'handle':7},'presentation':{'owner':{'handle':298}}}
        h={'hud':{'handle':8},'presentation':{'owner':{'handle':0,'valid':False}}}
        return {'target':{'pawn_full_handle':298,'active':w},'after':{'player_pawns':[{'pawn':{'handle':298}}],'world_weapons':[w],'hud_models':[h]}}
    def test_orphan_in_global_collection_not_owned_filtered(self):
        r=m.owned_collections(self.fixture(),16,64);self.assertEqual(len(r['unmatched_CS2HUD_owner_rows']),1);self.assertEqual(r['all_owned_HUD_proxies'],[])
    def test_global_cap_fails(self):
        r=self.fixture();r['after']['hud_models']*=65
        with self.assertRaisesRegex(ValueError,'Global HUD'):m.owned_collections(r,16,64)
    def test_owned_cap_fails(self):
        r=self.fixture();r['after']['world_weapons']*=17
        with self.assertRaisesRegex(ValueError,'Selected-owner'):m.owned_collections(r,16,64)
    def test_duplicate_owned_identity_fails(self):
        r=self.fixture();r['after']['world_weapons']*=2
        with self.assertRaisesRegex(ValueError,'incomplete/duplicate'):m.owned_collections(r,16,64)
    def test_generated_source_and_parent_cleanup_exact(self):
        b=load(HERE/'build_backward_world_hud_diagnostic_14188_v2.py');actual=(HERE/'run_backward_world_hud_diagnostic_14188_v2.py').read_text();self.assertEqual(actual,b.render())
        parent=(HERE/'run_corrected_combined_noimage_14188_v14.py').read_text()
        marker='    finally:\n        if attempted and';self.assertEqual(actual[actual.index(marker):actual.index('\ndef main():')],parent[parent.index(marker):parent.index('\ndef main():')])
        self.assertIn('        try:\n            nc.connect()\n            record_console_commands',actual)
    def test_pause_only_no_resume_or_replay(self):
        import inspect
        s=inspect.getsource(m.pause_first_load);self.assertIn("['demo_step_tick 1','echo '+hold_marker]",s)
        self.assertNotIn("'demo_resume'",s);self.assertNotIn('playdemo_command',s);self.assertIn('confirmed=exact_tick',s)
if __name__=='__main__':unittest.main()
