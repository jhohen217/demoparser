import copy,importlib.util,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('presentation',Path(__file__).with_name('audit_native_presentation_14188_v1.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
BASE=0x180000000
def fixture():
    r={'comparison':{'verified':True},'after':{'player_pawns':[]},'actor_summaries':[],'render_object_observations':[]}
    for i in m.ROSTER:
        pawn={'index':i,'handle':32768+i,'entity':hex(0x100000+i*4096)};scene=0x200000+i*4096;mask=12 if i==381 else 1;model='agents/models/ctm_sas/ctm_sas.vmdl' if i==381 else 'agents/models/tm_phoenix/tm_phoenix.vmdl'
        r['after']['player_pawns'].append({'pawn':pawn,'presentation':{'scene':hex(scene),'scene_model_name':model,'mesh_group_mask':mask}})
        wi={'handle':100000+i,'entity':hex(0x300000+i*4096)};wp={'scene_owner':wi['entity'],'owner':pawn,'scene_model_name':'weapons/models/ssg08/weapon_ssg08.vmdl'};econ={'subclass_id':123,'item_definition_index':40}
        hi={'valid':True,'handle':200000+i,'entity':hex(0x400000+i*4096)};hud={'hud':hi,'presentation':{'scene_owner':hi['entity'],'owner':{**wi,'valid':True},'scene_model_name':wp['scene_model_name']},'owner_econ_identity':copy.deepcopy(econ)}
        w={'identity':wi,'rtti':'.?AVC_WeaponSSG08@@','presentation':wp,'econ_identity':econ};r['actor_summaries'].append({'source_pawn':i,'qualified':True,'summary':{'active':w,'HUD_weapon_proxies_for_exact_active':[hud],'inactive_same_owner':[]}})
        sample={'owner':int(pawn['entity'],0),'scene':scene,'mesh_group_mask':mask,'combined_nonzero':True,'plus58_u8':1,'plusa8_u8':1,'scene_dormant_u8':0,'object_count':2,'list_truncated':False,'objects':[{'combined_visibility_bit1':True},{'combined_visibility_bit1':True}]}
        r['render_object_observations'].append({'source_pawn':i,'qualified':True,'observation':{'identity':copy.deepcopy(pawn),'structure_equal':True,'before':copy.deepcopy(sample),'after':sample}})
    r['target']={'pawn_full_handle':r['after']['player_pawns'][0]['pawn']['handle']}
    return r
class Tests(unittest.TestCase):
    def test_fresh_Phoenix1_and_SAS12_have_body_groups(self):
        a=m.assets();self.assertEqual(a['body_models']['agents/models/tm_phoenix/tm_phoenix.vmdl']['thirdperson_group_bits'],3);self.assertEqual(a['body_models']['agents/models/ctm_sas/ctm_sas.vmdl']['thirdperson_group_bits'],12)
        r=m.audit(fixture());self.assertTrue(r['HUD_model_and_owner_consistency_pass']);self.assertTrue(r['all10_CPU_body_prerequisites_pass']);self.assertFalse(r['acceptance']);self.assertFalse(r['multiple_physical_held_weapons_measured'])
    def test_HUD_missing_or_duplicate_not_singleton(self):
        for proxies in ([],[0,0]):
            r=fixture();h=r['actor_summaries'][0]['summary']['HUD_weapon_proxies_for_exact_active'][0];r['actor_summaries'][0]['summary']['HUD_weapon_proxies_for_exact_active']=[h for _ in proxies]
            self.assertFalse(m.audit(r)['HUD_model_and_owner_consistency_pass'])
    def test_missing_nonselected_HUD_not_claimed_missing_world_weapon(self):
        r=fixture();r['actor_summaries'][1]['summary']['HUD_weapon_proxies_for_exact_active']=[]
        d=m.audit(r);self.assertTrue(d['HUD_model_and_owner_consistency_pass']);self.assertFalse(d['HUD'][1]['HUD_observed']);self.assertFalse(d['HUD'][1]['missing_nonselected_proxy_is_failure'])
    def test_HUD_selected_full_identity_required(self):
        for handle in (None,1,fixture()['target']['pawn_full_handle']+32768):
            r=fixture();r['target']['pawn_full_handle']=handle
            with self.assertRaises(ValueError):m.audit(r)
    def test_HUD_wrong_full_serial_entity_model_econ_or_scene_rejected(self):
        for change in ('serial','entity','model','subclass','item','scene','invalid'):
            r=fixture();h=r['actor_summaries'][0]['summary']['HUD_weapon_proxies_for_exact_active'][0]
            if change=='serial':h['presentation']['owner']['handle']+=32768
            elif change=='entity':h['presentation']['owner']['entity']='0xabcdef'
            elif change=='model':h['presentation']['scene_model_name']='wrong.vmdl'
            elif change=='subclass':h['owner_econ_identity']['subclass_id']+=1
            elif change=='item':h['owner_econ_identity']['item_definition_index']+=1
            elif change=='scene':h['presentation']['scene_owner']='0xabcdef'
            else:h['hud']['valid']=False
            self.assertFalse(m.audit(r)['HUD_model_and_owner_consistency_pass'],change)
    def test_knife_econ_correct_but_default_model_cannot_pass(self):
        r=fixture();s=r['actor_summaries'][6]['summary'];s['active']['econ_identity']['item_definition_index']=516;s['HUD_weapon_proxies_for_exact_active'][0]['owner_econ_identity']['item_definition_index']=516
        self.assertFalse(m.audit(r)['HUD_model_and_owner_consistency_pass']);path=m.assets()['knife_variants']['516']['model_player'];s['active']['presentation']['scene_model_name']=path;s['HUD_weapon_proxies_for_exact_active'][0]['presentation']['scene_model_name']=path
        self.assertTrue(m.audit(r)['HUD_model_and_owner_consistency_pass'])
    def test_body_firstperson_only_masks_do_not_pass_as_body(self):
        for actor,mask in [(0,4),(9,16)]:
            r=fixture();r['after']['player_pawns'][actor]['presentation']['mesh_group_mask']=mask
            for p in ('before','after'):r['render_object_observations'][actor]['observation'][p]['mesh_group_mask']=mask
            self.assertFalse(m.audit(r)['all10_CPU_body_prerequisites_pass'])
    def test_unknown_body_model_unqualified_without_alias(self):
        r=fixture();r['after']['player_pawns'][0]['presentation']['scene_model_name']='unknown/agent.vmdl';d=m.audit(r);self.assertFalse(d['bodies'][0]['mesh']['qualified_model']);self.assertFalse(d['all10_CPU_body_prerequisites_pass'])
    def test_a8_or_effective_object_bit_or_dormancy_blocks_prerequisite(self):
        for field in ('a8','object','dormant','count','truncated'):
            r=fixture();x=r['render_object_observations'][0]['observation']['after']
            if field=='a8':x['combined_nonzero']=False;x['plusa8_u8']=0
            elif field=='object':
                for obj in x['objects']:obj['combined_visibility_bit1']=False
            elif field=='dormant':x['scene_dormant_u8']=1
            elif field=='count':x['object_count']=0;x['objects']=[]
            else:x['list_truncated']=True
            self.assertFalse(m.audit(r)['all10_CPU_body_prerequisites_pass'],field)
    def test_hidden_subobject_is_allowed_and_body_object_not_identified(self):
        r=fixture();r['render_object_observations'][0]['observation']['after']['objects'][0]['combined_visibility_bit1']=False
        d=m.audit(r);self.assertTrue(d['all10_CPU_body_prerequisites_pass']);self.assertFalse(d['actual_body_sceneobject_identified']);self.assertEqual(d['bodies'][0]['object_flags'][1]['object_bit1'],[False,True])
    def test_catalog_ancillary_files_verified_against_proof_pins(self):
        from unittest.mock import patch
        real=Path.read_bytes;target=Path(m.assets()['items_game']['path'])
        def changed(p):return b'changed' if p==target else real(p)
        with patch.object(Path,'read_bytes',changed):
            with self.assertRaisesRegex(ValueError,'Presentation proof input changed'):m.verify_asset_inputs()
    def test_missing_observation_is_not_invented_visible(self):
        r=fixture();r['render_object_observations'].pop();d=m.audit(r);self.assertFalse(d['all10_CPU_body_prerequisites_pass']);self.assertTrue(d['bodies'][-1]['render_observation_missing_or_failed'])
    def test_other_identity_or_changed_component_structure_rejected(self):
        for field in ('serial','owner','scene','structure'):
            r=fixture();x=r['render_object_observations'][0]['observation']
            if field=='serial':x['identity']['handle']+=32768
            elif field=='owner':x['after']['owner']+=4096
            elif field=='scene':x['after']['scene']+=4096
            else:x['structure_equal']=False
            self.assertFalse(m.audit(r)['all10_CPU_body_prerequisites_pass'])
    def test_owned_inactive_holster_is_not_multiple_held_claim(self):
        r=fixture();s=r['actor_summaries'][0]['summary'];s['inactive_same_owner']=[{'identity':{'handle':300001},'presentation':{'scene_model_name':'holster.vmdl','scene_parent':'0x50000','m_hierarchyAttachName':973653956,'m_nParentAttachmentOrBone':15}}]
        d=m.audit(r);self.assertEqual(len(d['inactive_attachments']),1);self.assertFalse(d['multiple_physical_held_weapons_measured']);self.assertTrue(d['HUD_model_and_owner_consistency_pass'])
    def test_exact_M4S_source_blankitem_primaryRTTI_item60_model_branch(self):
        p=m.assets()['m4s_exact_identity_branch'];w={'rtti':p['native_rtti'],'identity':{'rtti':{'name':p['native_rtti'],'vtable':hex(BASE+int(p['primary_vtable_rva'],0)),'col':hex(BASE+int(p['COL_rva'],0)),'object_suboffset':0}},'econ_identity':{'subclass_id':4152478990,'item_definition_index':60},'presentation':{'scene_model_name':p['model_player']}};e={'weapon_class':'CWeaponM4A1','subclass_id':'4152478990','item_def_index':''}
        self.assertTrue(m.same_class(w,e,BASE)['equal'])
        for key in ('subclass','source_item','class','native_item','model','vtable','offset'):
            x=copy.deepcopy(w);y=copy.deepcopy(e)
            if key=='subclass':y['subclass_id']='2746029779'
            elif key=='source_item':y['item_def_index']='16'
            elif key=='class':y['weapon_class']='CWeaponAWP'
            elif key=='native_item':x['econ_identity']['item_definition_index']=16
            elif key=='model':x['presentation']['scene_model_name']='wrong.vmdl'
            elif key=='vtable':x['identity']['rtti']['vtable']=hex(BASE+1)
            else:x['identity']['rtti']['object_suboffset']=8
            self.assertFalse(m.same_class(x,y,BASE)['equal'],key)
if __name__=='__main__':unittest.main(verbosity=2)
