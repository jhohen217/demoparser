import ast, importlib.util, json, sys, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
RUNNER=Path(__file__).with_name('run_named_weapon_attachment_14188_v18.py')
spec=importlib.util.spec_from_file_location('attachment16_prepare_under_test',RUNNER)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
PROOF=ROOT/'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v5/genuine-recording-diagnostic-source-proof.json'
SCHEDULE=ROOT/'reports/build-transition-14188-20261001/awp-sas-v4-reference-audit/genuine-recording-diagnostic-v6/awp-sas-recorded-reference-schedule-v6.json'
DEMO=ROOT/'.scratch/ag2-viewer-awp-sas-control-v4-root/awp-sas-control.dem'
DEMO_SHA='100C1FF95DB3CEEA213B561EBA7AD093D51974709E4008F5E4004C2E5EF506E5'

class Attachment16ReferencePrepareTests(unittest.TestCase):
    def call(self, **kw):
        args=dict(out=ROOT/'.scratch/attachment16-cpu-test-unused',demo=DEMO,pin=DEMO_SHA,
                  schedule=SCHEDULE,kind='diagnostic',proof=PROOF,proof_sha=m.sha(PROOF),
                  source_kind='genuine_recording_diagnostic')
        args.update(kw)
        return m.prepare(**args)

    def test_exact_sourceproof_schedule_prepare_as_diagnostic_only(self):
        plan=self.call(out=ROOT/'.scratch/attachment16-cpu-test-valid-plan')
        self.assertEqual(plan['schema'],'named-weapon-attachment-plan.14188.v18')
        self.assertEqual(plan['kind'],'diagnostic')
        self.assertEqual(plan['source_kind'],'genuine_recording_diagnostic')
        self.assertEqual(plan['samples'][0]['tick'],1300)
        self.assertEqual(plan['samples'][0]['label'],'AwpSasRef1300')
        self.assertEqual(plan['samples'][0]['active_rtti'],'.?AVC_Knife@@')
        self.assertNotEqual(plan['samples'][0]['active_rtti'],'.?AVCKnife@@')
        self.assertEqual(plan['samples'][0]['steps'],[])
        self.assertEqual(plan['samples'][0]['inactive_weapon']['item_definition_index'],9)
        self.assertEqual(plan['samples'][0]['weapon_model'],'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl')
        self.assertEqual(plan['reference_source_admission']['schema'],'awp-sas-source-reference-admission.14188.v2')
        self.assertFalse(plan['acceptance'])
        self.assertIn(str(PROOF),plan['pins'])
        self.assertIn(str(SCHEDULE),plan['pins'])
        self.assertIn(str(m.SNAPSHOT_PROTOCOL_FIXTURE),plan['pins'])

    def test_wrong_scope_or_wrong_schedule_fails_during_prepare(self):
        with self.assertRaisesRegex(ValueError,'source admission|Unknown source'):
            self.call(source_kind='candidate')
        with self.assertRaisesRegex(ValueError,'schedule pin differs'):
            m.reference_admission.verify(DEMO,DEMO_SHA,PROOF,m.sha(PROOF),SCHEDULE,'0'*64)

    def test_reference_module_rejects_other_demo_even_with_same_schedule(self):
        with self.assertRaisesRegex(ValueError,'Reference DEM'):
            m.reference_admission.verify(DEMO, '0'*64, PROOF,m.sha(PROOF),SCHEDULE,m.sha(SCHEDULE))

    def test_production_actor_reader_requires_inactive_owned_awp_with_active_knife(self):
        plan=self.call(out=ROOT/'.scratch/attachment16-cpu-test-actor-plan')
        sample=plan['samples'][0]
        pawn={'index':421,'handle':777}
        active={'identity':{'handle':101,'entity':'knife-entity','rtti':{'name':'.?AVC_Knife@@'}},
                'econ_identity':{'item_definition_index':42,'subclass_id':294910436},
                'presentation':{'scene_model_name':'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl',
                                'owner':{'handle':777},'scene_owner':'knife-entity'}}
        awp={'identity':{'handle':202,'entity':'awp-entity','rtti':{'name':'.?AVC_WeaponAWP@@'}},
             'econ_identity':{'item_definition_index':9,'subclass_id':2473296462},
             'presentation':{'scene_model_name':'weapons/models/awp/weapon_snip_awp.vmdl',
                             'owner':{'handle':777},'scene_owner':'awp-entity'}}
        state={'observer_target_is_census_target':True,
               'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3}}},
               'after':{'player_pawns':[{'pawn':pawn,'presentation':{'scene_model_name':'agents/models/ctm_sas/ctm_sas.vmdl'}}]},
               'target':{'HUD_match_measured':True,'active':active,'inactive_same_owner':[awp]}}
        actor,weapons=m.sample_actor(state,sample)
        self.assertEqual(actor['pawn']['handle'],777)
        self.assertEqual({w['econ_identity']['item_definition_index'] for w in weapons},{9,42})
        bad=json.loads(json.dumps(state));bad['target']['inactive_same_owner'][0]['presentation']['owner']['handle']=778
        with self.assertRaisesRegex(ValueError,'Full weapon owner'):
            m.sample_actor(bad,sample)
        missing=json.loads(json.dumps(state));missing['target']['inactive_same_owner']=[]
        with self.assertRaisesRegex(ValueError,'inactive same-owner AWP'):
            m.sample_actor(missing,sample)
        wrong_model=json.loads(json.dumps(state));wrong_model['target']['inactive_same_owner'][0]['presentation']['scene_model_name']=active['presentation']['scene_model_name']
        with self.assertRaisesRegex(ValueError,'scene model'):
            m.sample_actor(wrong_model,sample)

    def test_snapshot_dispatch_and_all_finally_bodies_match_frozen_v15(self):
        old=ast.parse(Path(__file__).with_name('run_named_weapon_attachment_14188_v15.py').read_text())
        new=ast.parse(RUNNER.read_text())
        def execute(tree):return next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute')
        old_exec,new_exec=execute(old),execute(new)
        def snapshot_call(node):
            return [n for n in ast.walk(node) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                    and n.func.id=='call' and any(isinstance(x,ast.Constant) and x.value=='snapshot' for x in ast.walk(n))]
        self.assertEqual(len(snapshot_call(old_exec)),1)
        self.assertEqual(ast.dump(snapshot_call(old_exec)[0],include_attributes=False),
                         ast.dump(snapshot_call(new_exec)[0],include_attributes=False))
        def finalizers(node):
            return [ast.dump(ast.Module(body=n.finalbody,type_ignores=[]),include_attributes=False) for n in ast.walk(node)
                    if isinstance(n,ast.Try) and n.finalbody]
        self.assertEqual(finalizers(old_exec),finalizers(new_exec))


    def test_actual_selector_rejects_underscored_label_and_accepts_v18_label_gate(self):
        selector=m.NAMED_SELECTOR
        old=selector.admit_names
        selector.admit_names=lambda evidence,target,data:{'spec_player_argument':'\"Jimmy\"','pawn':{'handle':777,'entity':421,'identity':{'full_handle':777}},'controller':{'handle':888},'name':'Jimmy'}
        class Session:
            data={}
            def assert_owned(self): pass
        class NC: pass
        nc=NC()
        sentinel=RuntimeError('selector label gate passed')
        def write(*args): raise sentinel
        try:
            with self.assertRaisesRegex(ValueError,'Unsafe selection label'):
                selector.select(nc,1300,421,Session(),ROOT/'.scratch',lambda:{},lambda label:None,lambda n,t:n,write,attempt_label='awp_sas_ref1300')
            with self.assertRaisesRegex(RuntimeError,'selector label gate passed'):
                selector.select(nc,1300,421,Session(),ROOT/'.scratch',lambda:{},lambda label:None,lambda n,t:n,write,attempt_label='AwpSasRef1300')
        finally: selector.admit_names=old

if __name__=='__main__': unittest.main(verbosity=2)
