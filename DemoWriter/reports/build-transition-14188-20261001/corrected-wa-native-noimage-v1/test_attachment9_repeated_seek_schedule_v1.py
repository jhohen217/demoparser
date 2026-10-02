"""Execute frozen Attachment9 with the actual three-row pending schedule."""
import hashlib,json,types,unittest
from pathlib import Path
import test_two_tick_attachment_flow_14188_v9 as previous
HERE=Path(__file__).resolve().parent
SCHEDULE=HERE.parent/'two-tick-geometry-cpu-checkpoint-v1/candidate326-awp-pending-schedule.json'
SCHEDULE_SHA='AEE67054AC43D9519B6D572455E099F2DAE33DF67524D65647D78D56911309F9'
RUNNER_SHA='7A0CCDCC0D039EE36B85674E7E6F090D719C4C1E891F792D8920A68235CB9AC7'
def fixture(wrong_second_generation=False):
    s=previous.s
    s=s.replace('md=a.models()','md=a.models(m.MODEL)').replace("'tm_phoenix' in x['model']","'ctm_sas' in x['model']").replace("'knife_push' in x['model']","'knife_default_ct' in x['model']")
    s=s.replace('33066','33094').replace("pawn={'index':298","pawn={'index':326")
    s=s.replace("'item_definition_index':516,'subclass_id':4269888884","'item_definition_index':42,'subclass_id':294910436")
    s=s.replace("pp=td/'plan.json';m.write(pp,plan)","plan['samples']=json.loads(Path("+repr(str(SCHEDULE))+").read_text())['samples'];pp=td/'plan.json';m.write(pp,plan)")
    s=s.replace("def command(self,c,timeout=5):\n", "def command(self,c,timeout=5):\n                    nonlocal tick\n                    if c==['demo_step_tick 1']:tick+=2\n")
    if wrong_second_generation:
        s=s.replace("dest=Path(argv[argv.index('--output')+1]);r=world()","dest=Path(argv[argv.index('--output')+1]);r=world()\n                    if dest.stem.startswith('Awp326Step1549-selector-'):r['desired_target_identity']=dict(pawn,handle=pawn['handle']+32768)")
    s=s.replace("r=json.loads((out/'attachment-validation-receipt.json').read_text());return r,events,error","r=json.loads((out/'attachment-validation-receipt.json').read_text());evidence={str(p.relative_to(out)):json.loads(p.read_text()) for p in out.glob('named-selector-*.json')};events.append(('selectorEvidence',evidence));return r,events,error")
    module=types.ModuleType('actual_attachment9_repeated_seek_external_fixture');module.__file__=str(HERE/'test_named_weapon_attachment_14188_v1.py');exec(compile(s,module.__file__,'exec'),module.__dict__)
    return module
class Tests(unittest.TestCase):
    def test_actual_three_samples_repeat1547_and_retain_three_distinct_attempts(self):
        f=fixture();r,e,ex=f.Tests().run_flow();self.assertIsNone(ex,repr(ex));self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0)
        self.assertEqual(len(r['measurements']),6);self.assertEqual([s['target_index'] for s in r['selectors']],[326]*3);self.assertEqual([s['selection_transactions'] for s in r['selectors']],[1]*3)
        evidence=next(x[1] for x in e if type(x) is tuple and x[0]=='selectorEvidence')
        finals={p:v for p,v in evidence.items() if not p.endswith(('-before.json','-reply.json'))};self.assertEqual(len(finals),3)
        self.assertEqual(set(finals),{'named-selector-1549-326-Awp326Direct1549.json','named-selector-1547-326-Awp326Step1549.json','named-selector-1547-326-Awp326Step1551.json'})
        self.assertEqual(len(evidence),9);self.assertTrue(all(v.get('qualified') is True for v in finals.values()));self.assertEqual(sum(x==['demo_step_tick 1'] for x in e),3)
        self.assertEqual([x for x in e if type(x) is tuple and x[0]=='seek'],[('seek',7750),('seek',1549),('seek',7750),('seek',1547),('seek',7750),('seek',1547)])
        self.assertFalse(r['acceptance']);self.assertNotIn('local_binding_calibration',r)
    def test_second_sample_wrong_generation_keeps_raw_reply_and_normalcleanup(self):
        f=fixture(True);r,e,ex=f.Tests().run_flow();self.assertIsInstance(ex,ValueError);self.assertIn('full generation changed',r['failure']['message']);self.assertTrue(r['closed']);self.assertEqual(r['owned_exit_code'],0)
        evidence=next(x[1] for x in e if type(x) is tuple and x[0]=='selectorEvidence');p='named-selector-1547-326-Awp326Step1549.json';self.assertIn(p,evidence);self.assertIn(p.replace('.json','-reply.json'),evidence);self.assertIn('failure',evidence[p]);self.assertEqual(len(r['selectors']),1)
    def test_frozen_sources_and_actual_pending_schedule(self):
        self.assertEqual(hashlib.sha256((HERE/'run_named_weapon_attachment_14188_v9.py').read_bytes()).hexdigest().upper(),RUNNER_SHA);self.assertEqual(hashlib.sha256(SCHEDULE.read_bytes()).hexdigest().upper(),SCHEDULE_SHA)
        f=fixture();self.assertEqual(len(f.m.validate_schedule(json.loads(SCHEDULE.read_text()))),3)
if __name__=='__main__':unittest.main(verbosity=2)
