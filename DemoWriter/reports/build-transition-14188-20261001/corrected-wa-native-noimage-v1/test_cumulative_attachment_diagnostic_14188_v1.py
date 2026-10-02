"""Real maintained preparation/execution chain; only final native boundary stubbed.

The positive composition test mocks the unavailable future cumulative audit,
explicitly not a donor qualification. Pure resident checks use actual disk rows.
"""
import copy, importlib.util, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('cumulative_test',HERE/'run_cumulative_rebuild_attachment_diagnostic_14188_v1.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
MANIFEST=m.ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
MH='1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
DEMO=m.ROOT/'.scratch/awp-sequence-one-field-ab-v2/diagnostic.dem'
OUT=m.ROOT/'.scratch/cumulative-adapter-cpu-test-no-native-output'

class CompositionTests(unittest.TestCase):
    def setUp(self):
        self.base,self.verifier,*_=m.v3.load_base('v20')
        v2,_,_=m.v3.modules();v1,_=v2._modules();v1.bind(self.base,self.verifier,MANIFEST,MH)
        self.temp=tempfile.TemporaryDirectory(dir=str(m.ROOT/'.scratch'))
        self.addCleanup(self.temp.cleanup);self.dir=Path(self.temp.name)
        self.proof=self.dir/'fixture-not-a-qualified-audit.json';self.proof.write_text('{}')
        self.schedule=self.dir/'schedule.json';s=json.loads(m.BASE_SCHEDULE.read_text())
        s['mapping_proof']={'path':str(self.proof.resolve()),'sha256':m.sha(self.proof)}
        self.schedule.write_text(json.dumps(s))
        self.admitted={'source_pins':{str(self.proof):m.sha(self.proof)},'native_success_inherited':False,'acceptance':False}
    def prepared(self):
        with patch.object(m.admission,'verify',return_value=self.admitted):
            return m.prepare(self.base,self.verifier,'v20',MANIFEST,MH,OUT,DEMO,m.sha(DEMO),self.schedule,'diagnostic',self.proof,m.sha(self.proof))
    def test_real_prepare_json_and_guard_ancestry(self):
        p=self.prepared();self.assertEqual(p,json.loads(json.dumps(p)))
        self.assertEqual(p['candidate'],str(DEMO.resolve()));self.assertEqual(p['proof'],str(self.proof.resolve()))
        self.assertEqual(p['original_only_ancestry']['candidate_sha256'],m.BASE_SHA)
        self.assertEqual(p['startup_claimed_tick_contract'],[0,1]);self.assertEqual(p['requested_launch_contract']['fps_max'],30)
        self.assertFalse(p['native_success_inherited']);self.assertFalse(p['full_noimage_validation_passed'])
        self.assertTrue(all(m.sha(path)==h for path,h in p['pins'].items()))
    def test_bad_scope_and_original_demo_refused_before_audit(self):
        with patch.object(m.admission,'verify') as called:
            for demo,kind in ((m.BASE,'diagnostic'),(DEMO,'candidate')):
                with self.assertRaises(ValueError):m.prepare(self.base,self.verifier,'v20',MANIFEST,MH,OUT,demo,m.sha(demo),self.schedule,kind,self.proof,m.sha(self.proof))
            called.assert_not_called()
    def test_foreign_schedule_refused(self):
        s=json.loads(self.schedule.read_text());s['samples'][0]['target_index']=298;self.schedule.write_text(json.dumps(s))
        with patch.object(m.admission,'verify',return_value=self.admitted):
            with self.assertRaisesRegex(ValueError,'original direct1549'):m.prepare(self.base,self.verifier,'v20',MANIFEST,MH,OUT,DEMO,m.sha(DEMO),self.schedule,'diagnostic',self.proof,m.sha(self.proof))
    def test_missing_future_audit_refuses_real_verifier(self):
        with self.assertRaisesRegex(ValueError,'Wrong cumulative diagnostic scope'):m.admission.verify(self.proof,m.sha(self.proof),DEMO,m.sha(DEMO))
    def test_real_v3_v1_execute_reprepare_no_native(self):
        p=self.prepared();path=self.dir/'plan.json';path.write_text(json.dumps(p))
        v2,startup,metric=m.v3.modules();v1,_=v2._modules();old_load=m.v3.load_base;observed=[]
        def intercepted(version):
            base,verifier,*rest=old_load(version)
            def boundary(path,pin):
                disk=json.loads(Path(path).read_text());actual=base.prepare(Path(disk['output']),Path(disk['candidate']),disk['candidate_sha256'],Path(disk['schedule']),disk['kind'],Path(disk['proof']),disk['proof_sha256'],disk['source_kind'])
                self.assertEqual(actual,disk);observed.append(True);return 'NO_NATIVE_BOUNDARY'
            base.execute=boundary;return base,verifier,*rest
        with patch.object(m.admission,'verify',return_value=self.admitted),patch.object(v2,'_modules',return_value=(v1,startup)),patch.object(m.v3,'modules',return_value=(v2,startup,metric)),patch.object(m.v3,'load_base',side_effect=intercepted):
            self.assertEqual(m.execute(path,m.sha(path),MANIFEST,MH),'NO_NATIVE_BOUNDARY')
        self.assertEqual(observed,[True])
    def test_changed_plan_refused_before_external_boundary(self):
        p=self.prepared();p['acceptance']=True;path=self.dir/'wrong.json';path.write_text(json.dumps(p))
        with patch.object(m.v3,'_execute') as native:
            with self.assertRaisesRegex(ValueError,'scope overclaims'):m.execute(path,m.sha(path),MANIFEST,MH)
            native.assert_not_called()

class ActualResidentTests(unittest.TestCase):
    def test_real_closed_v10_origin_and_audit_time_prefix(self):
        p=m.ROOT/'.scratch/wb326-inventory-v10-run-root/run-0d616164a9/result.json'
        a=m.admission.closed_origin(p)
        self.assertEqual(a['result']['sha256'],'6E284111E89DCD14A3B5890C0A2F5EF34C583A29397001312BB8FF0B34EB0F36')
        self.assertEqual(a['audit_time_prefix']['bytes'],129395)
        self.assertEqual(a['audit_time_prefix']['final_appended_bytes'],3059)
        self.assertTrue(a['audit_time_prefix']['full_raw_recomputed_unchanged'])
    def setUp(self):
        f=m.ROOT/'.scratch/awp-donor-inventory1549/all10';wb=m.ROOT/'.scratch/final-graft-cumulative-v5-root/wB'
        pin=lambda p:{'path':str(p),'sha256':m.sha(p)}
        self.operands={key:pin(f/(key.replace('_','-')+'-rows.json')) for key in ('source_actor','candidate_actor')}
        for key in ('source_weapons','candidate_weapons'):self.operands[key]=pin(f/(key.replace('_','-').replace('weapons','weapon')+'-rows.json'))
        self.operands['source_events']=pin(wb/'weapon-identity-source/entity-events.json')
        # Historical fixture has identical wire generations; a future audit
        # must provide its independently exported candidate event operand.
        self.operands['candidate_events']=self.operands['source_events']
    def test_actual_326_complete_vector_and_model_domains(self):
        a=m.admission.resident326(self.operands)
        self.assertEqual(a['pawn_full_handle'],11288902);self.assertEqual(len(a['complete_vector']),5)
        self.assertEqual(a['active']['handle'],5981075);self.assertEqual(a['inactive_awp']['handle'],7914046)
        self.assertEqual(a['inactive_awp']['serial'],483);self.assertEqual(a['body_bones'],94)
        self.assertNotEqual(a['source_legacy_model_resource_id'],a['candidate_current_model_resource_id'])
    def test_actual_wrong_owner_and_current_model_refused(self):
        for key,field,value in [('candidate_weapons','.m_hOwnerEntity','U32(11288903)'),('candidate_actor','.m_hModel','U64(1)')]:
            rows=m.admission.report(self.operands[key]);rows=copy.deepcopy(rows)
            selected=[r for r in rows if r.get('tick')==1549 and r.get('entity_id')==(574 if key=='candidate_weapons' else 326) and str(r.get('field_name','')).endswith(field)]
            self.assertEqual(len(selected),1);selected[0]['value']=value
            with tempfile.TemporaryDirectory(dir=str(m.ROOT/'.scratch')) as tmp:
                path=Path(tmp)/'mutated.json';path.write_text(json.dumps(rows));op=copy.deepcopy(self.operands);op[key]={'path':str(path),'sha256':m.sha(path)}
                with self.assertRaises(ValueError):m.admission.resident326(op)

if __name__=='__main__':unittest.main(verbosity=2)
