import copy, importlib.util, json, sys, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
P=Path(__file__).with_name('admit_awp_sas_reference_diagnostic_14188_v1.py')
spec=importlib.util.spec_from_file_location('awp_sas_reference_diagnostic_v1',P)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins=m._verify_pins()
        cls.audit=json.loads(m.AUDIT.read_text(encoding='utf-8'))
        cls.audit_v2=json.loads(m.AUDIT_V2.read_text(encoding='utf-8'))
        cls.model_proof=json.loads(m.RECORDED_MODEL_PROOF.read_text(encoding='utf-8'))
        cls.result=json.loads(m.RESULT.read_text(encoding='utf-8'))
        cls.inventory=json.loads(m.INVENTORY.read_text(encoding='utf-8'))
        cls.copy=json.loads(m.COPY_RECEIPT.read_text(encoding='utf-8'))
        cls.censuses=[json.loads(p.read_text(encoding='utf-8')) for p in m.FINAL_CENSUSES]
        import csv
        with m.TIMELINE.open(encoding='utf-8',newline='') as f: cls.timeline=list(csv.DictReader(f))
        cls.demo_sha=m.sha(m.DEMO);cls.pins=pins

    def validate(self,**changes):
        args={'audit':copy.deepcopy(self.audit),'audit_v2':copy.deepcopy(self.audit_v2),
              'model_proof':copy.deepcopy(self.model_proof),'result':copy.deepcopy(self.result),
              'inventory':copy.deepcopy(self.inventory),'copy_receipt':copy.deepcopy(self.copy),
              'census_rows':copy.deepcopy(self.censuses),'timeline_rows':copy.deepcopy(self.timeline),
              'demo_sha':self.demo_sha}
        for key,value in changes.items():args[key]=value
        return m.validate_documents(**args)

    def test_actual_reference_bundle_admitted_only_as_diagnostic_schedule(self):
        proof=self.validate()
        self.assertEqual(proof['recorded_source_actor']['entity_index'],421)
        self.assertEqual(proof['recorded_source_actor']['source_model_path'],
                         'agents/models/ctm_sas/ctm_sas.vmdl')
        self.assertEqual(proof['recorded_source_actor']['source_full_handle'],3621285)
        self.assertTrue(proof['scope']['source_actor_model_proven'])
        self.assertFalse(proof['recorded_source_actor']['runtime_live_handle_equivalence'])
        self.assertEqual(proof['source_events']['awp_add_tick'],1096)
        self.assertEqual(proof['source_events']['knife_add_and_active_tick'],1293)
        self.assertFalse(proof['scope']['acceptance'])
        schedule=m.build_schedule(Path('proof.json'),'a'*64)
        self.assertEqual(schedule['observer_control_index'],421)
        self.assertEqual(schedule['samples'][0]['seek'],schedule['samples'][0]['tick'])
        self.assertEqual(schedule['backward_anchor_tick'],2200)
        self.assertEqual(schedule['samples'][0]['inactive_weapon']['item_definition_index'],9)
        self.assertEqual(schedule['samples'][0]['inactive_weapon']['subclass_id'],2473296462)
        self.assertTrue(schedule['samples'][0]['inactive_weapon']['owner_must_match_fresh_pawn_full_handle'])

    def test_original_failed_status_is_preserved(self):
        result=copy.deepcopy(self.result);result['status']='pass'
        with self.assertRaisesRegex(ValueError,'V4 owned run completion'):
            self.validate(result=result)

    def test_unverified_recorded_model_cannot_be_promoted(self):
        audit=copy.deepcopy(self.audit);audit['recorded_actor']['model']='agents/models/ctm_sas/ctm_sas.vmdl'
        with self.assertRaisesRegex(ValueError,'Recorded actor identity limits'):
            self.validate(audit=audit)

    def test_v2_wrong_reciprocal_actor_or_model_is_rejected(self):
        for field,value in [('model_path','agents/models/ctm_phoenix/ctm_phoenix.vmdl'),
                            ('model_resource_id',1),('team',2)]:
            a2=copy.deepcopy(self.audit_v2)
            a2['recorded_actor']['body'][field]=value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(audit_v2=a2)
        a2=copy.deepcopy(self.audit_v2)
        a2['recorded_actor']['controller']['name']='OtherPlayer'
        with self.assertRaisesRegex(ValueError,'Recorded SourceTV pawn/controller'):
            self.validate(audit_v2=a2)

    def test_v2_resident_item_owner_or_serial_mutation_is_rejected(self):
        for field_name,value in [('CWeaponAWP.m_iItemDefinitionIndex','U32(10)'),
                                 ('CWeaponAWP.m_hOwnerEntity','U32(999)'),
                                 ('CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon','U32(11714884)')]:
            a2=copy.deepcopy(self.audit_v2)
            row=next(r for r in a2['resident_export']['selected_baseline_rows']
                     if r['tick']==1300 and r['field_name']==field_name)
            row['value']=value
            with self.subTest(field=field_name), self.assertRaisesRegex(ValueError,'SourceTV resident'):
                self.validate(audit_v2=a2)

    def test_any_final_census_occupancy_or_baseline_change_rejects(self):
        for mutate in ('app','port','baseline'):
            rows=copy.deepcopy(self.censuses)
            if mutate=='app':rows[1]['apps']=[{'name':'cs2.exe'}]
            elif mutate=='port':rows[1]['ports']=[{'local_port':31402}]
            else:rows[1]['baselines'][0]['matches']=False
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):
                self.validate(census_rows=rows)

    def test_missing_or_changed_source_event_rejects(self):
        rows=copy.deepcopy(self.timeline)
        rows=[r for r in rows if not (r['pawn_entity']=='421' and r['weapon_class']=='CWeaponAWP')]
        with self.assertRaisesRegex(ValueError,'SourceTV event rows'):
            self.validate(timeline_rows=rows)

    def test_tampered_live_inventory_owner_rejects(self):
        inv=copy.deepcopy(self.inventory)
        next(w for w in inv['selected']['weapons'] if w['item_definition_index']==9)['owner_full_handle']+=1
        with self.assertRaisesRegex(ValueError,'Live pre-record ownership'):
            self.validate(inventory=inv)

if __name__=='__main__':unittest.main(verbosity=2)
