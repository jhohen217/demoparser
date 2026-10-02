import importlib.util, json, tempfile, unittest
from pathlib import Path

SRC = Path(__file__).with_name('attachment_startup_tick01_14188_v1.py')
SPEC = importlib.util.spec_from_file_location('attachment_startup_tick01_test', SRC)
MOD = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(MOD)

DEMO = Path(__file__).resolve()

class Session:
    def __init__(self, tick=1, path=None, sha=None):
        self.data = {'demo_path': str(path or DEMO), 'demo_sha256_pin': sha or MOD._sha(path or DEMO),
                     'paused_after_load_demo_tick': tick, 'owner_token': 'owned-token'}
        self.assertions = 0
    def assert_owned(self): self.assertions += 1

class Net:
    def __init__(self, stable=0, mark=None):
        self.stable = stable
        self.mark = mark or f"Marked tick {stable} in '{DEMO}'"
        self.commands=[]; self.stables=[]
    def command(self, commands, timeout):
        self.commands.append((commands,timeout))
        return self.mark if commands == ['demo_marktick'] else 'ack'
    def stable_tick(self, reads, timeout): self.stables.append((reads,timeout)); return self.stable

class StartupTests(unittest.TestCase):
    def run_case(self, tick=1, stable=0, mark=None):
        with tempfile.TemporaryDirectory() as td:
            net=Net(stable,mark); sess=Session(tick)
            row=MOD.pause_first_load(net, object(), DEMO, sess, Path(td), lambda *_: None)
            return row,net,sess,{p.name:json.loads(p.read_text()) for p in Path(td).glob('*.json')}

    def test_actual_claim_one_uses_same_pause_and_three_stable_reads(self):
        row,net,sess,files=self.run_case(tick=1,stable=1)
        self.assertEqual(row['helper_claimed_paused_tick'],1)
        self.assertEqual(row['actual_initial_tick'],1)
        self.assertEqual(net.commands, [(['demo_timescale 1','demo_pause'],8), (['demo_marktick'],8)])
        self.assertEqual(net.stables,[(3,20)])
        self.assertEqual((row['bounded_step_dispatches'],row['resume_dispatches'],row['playdemo_dispatches']),(0,0,0))
        self.assertEqual(files['startup-pause-acknowledgement.json']['measurement_exact_brackets_begin_at_anchor'],7750)

    def test_candidate_claim_zero_remains_admitted(self):
        row,_,_,_=self.run_case(tick=0,stable=0)
        self.assertEqual(row['helper_claimed_paused_tick'],0)

    def test_additive_adapter_rebinds_only_the_existing_startup_entrypoint(self):
        adapter_path=SRC.with_name('run_named_attachment_with_recovery_manifest_14188_v2.py')
        spec=importlib.util.spec_from_file_location('attachment_manifest_v2_startup_test',adapter_path)
        adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)
        base,*_=adapter.load_base('v20')
        installed=base.parent.cadence.startup
        expected=adapter._modules()[1].pause_first_load
        self.assertEqual(Path(installed.__code__.co_filename).resolve(),SRC.resolve())
        self.assertEqual(installed.__code__.co_code,expected.__code__.co_code)

    def test_create_new_evidence_files_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td);(out/'first-load-pause-setup.json').write_text('preserve',encoding='utf-8')
            net=Net(1);sess=Session(1)
            with self.assertRaises(FileExistsError):
                MOD.pause_first_load(net,object(),DEMO,sess,out,lambda *_: None)
            self.assertEqual((out/'first-load-pause-setup.json').read_text(encoding='utf-8'),'preserve')
            self.assertEqual(net.commands,[(['demo_timescale 1','demo_pause'],8)])

    def test_non_int_or_out_of_range_claim_fails_before_console(self):
        for claimed in (True,False,2,-1,'1',None):
            with self.subTest(claimed=claimed), tempfile.TemporaryDirectory() as td:
                net=Net(1);sess=Session(claimed)
                with self.assertRaises(ValueError): MOD.pause_first_load(net,object(),DEMO,sess,Path(td))
                self.assertEqual(net.commands,[]);self.assertEqual(net.stables,[])

    def test_path_or_hash_mismatch_fails_before_console(self):
        for field,value in [('demo_path','other.dem'),('demo_sha256_pin','0'*64)]:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as td:
                sess=Session(1);sess.data[field]=value;net=Net(1)
                with self.assertRaises(ValueError): MOD.pause_first_load(net,object(),DEMO,sess,Path(td))
                self.assertEqual(net.commands,[])

    def test_settle_cursor_and_exact_fresh_ack_remain_strict(self):
        for stable,mark in ((True,None),(-1,None),(601,None),(1,f"Marked tick 2 in '{DEMO}'"),
                            (1,"Marked tick 1 in '"+str(DEMO)+"'\nMarked tick 1 in '"+str(DEMO)+"'")):
            with self.subTest(stable=stable,mark=mark), tempfile.TemporaryDirectory() as td:
                net=Net(stable,mark);sess=Session(1)
                with self.assertRaises(ValueError): MOD.pause_first_load(net,object(),DEMO,sess,Path(td))
                self.assertEqual(net.commands[0][0],['demo_timescale 1','demo_pause'])
                self.assertEqual(net.stables,[(3,20)])

if __name__=='__main__': unittest.main()
