import copy,importlib.util,struct,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).with_name('read_owned_world_14188_v1.py')
s=importlib.util.spec_from_file_location('wa_world_test',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

def fixture():
    pawn={'index':143,'valid':True,'handle':32911,'entity':'0x10000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
    weapon={'identity':{'handle':65454,'entity':'0x20000'},'presentation':{'owner':pawn,'scene_owner':'0x20000','scene_model_name':'weapons/models/ssg08/ssg08.vmdl','scene_parent':'0x30000'}}
    proxy={'rtti':'.?AVC_CS2HudModelWeapon@@','presentation':{'owner':{'handle':65454}}}
    inactive={'identity':{'handle':65455},'presentation':{'owner':pawn,'scene_parent':'0x0'}}
    return {'player_pawns':[{'pawn':pawn,'active_weapon':{'valid':True,'handle':65454}}],
        'world_weapons':[weapon,inactive],'hud_models':[proxy]}

class Tests(unittest.TestCase):
    def test_exact_owner_hud_and_detached_inactive(self):
        r=m.target_summary(fixture(),143,32911)
        self.assertTrue(r['HUD_match_measured']);self.assertEqual(len(r['detached_inactive_same_owner']),1)
        self.assertFalse(r['multiple_active_weapons_claim'])
    def test_wrong_full_serial_rejects(self):
        with self.assertRaisesRegex(ValueError,'full serial'):m.target_summary(fixture(),143,143)
    def test_wrong_owner_rejects(self):
        f=fixture();f['world_weapons'][0]['presentation']['owner']={'valid':True,'handle':32848}
        with self.assertRaisesRegex(ValueError,'owner differs'):m.target_summary(f,143)
    def test_foreign_hud_not_match(self):
        f=fixture();f['hud_models'][0]['presentation']['owner']['handle']=65455
        self.assertFalse(m.target_summary(f,143)['HUD_match_measured'])
    def test_missing_active_model_rejects(self):
        f=fixture();f['world_weapons'][0]['presentation']['scene_model_name']=None
        with self.assertRaisesRegex(ValueError,'model absent'):m.target_summary(f,143)
    def test_duplicate_active_identity_rejects(self):
        f=fixture();f['world_weapons'].append(copy.deepcopy(f['world_weapons'][0]))
        with self.assertRaisesRegex(ValueError,'duplicated'):m.target_summary(f,143)
    def test_missing_pawn_rejects(self):
        with self.assertRaisesRegex(ValueError,'pawn missing'):m.target_summary(fixture(),144)
    def test_raw_component_cap_nullable_and_combined(self):
        class R:
            def read(self,a,n):
                memory={0x10338:struct.pack('<Q',0x50000),0x50008:struct.pack('<Q',0x10000),
                        0x50058:b'\x01',0x500a8:b'\x00',0x50038:struct.pack('<i',12),0x50040:struct.pack('<Q',0x60000)}
                return memory.get(a,struct.pack('<Q',0x70000+a) if 0x60000<=a<0x60040 else None)
        schema={'C_BaseEntity':{'fields':{'m_pRenderComponent':0x338}}}
        r=m.raw_component(R(),{'entity':'0x10000'},schema)
        self.assertFalse(r['combined_nonzero']);self.assertTrue(r['owner_matches_entity'])
        self.assertEqual(len(r['object_pointers']),8);self.assertTrue(r['list_truncated'])
        self.assertTrue(r['excluded_from_stable_admission'])
        class Missing:
            def read(self,a,n):return None
        self.assertIsNone(m.raw_component(Missing(),{'entity':'0x10000'},schema)['component'])
    def test_frame_normalization_preserves_cursor_pointer_time_tick(self):
        c={'pointer':1,'client_frame':10,'client_time':5.0,'client_tick':100}
        d={**c,'client_frame':11};self.assertEqual(m.cursor(c),m.cursor(d))
        for k,v in [('pointer',2),('client_time',5.1),('client_tick',101)]:self.assertNotEqual(m.cursor(c),m.cursor({**c,k:v}))
    def test_exact_current_schema_pins(self):
        self.assertEqual(m.sha(m.SCHEMA),m.SCHEMA_SHA);self.assertEqual(m.sha(m.SCHEMA_PROOF),m.SCHEMA_PROOF_SHA)

if __name__=='__main__':unittest.main(verbosity=2)
