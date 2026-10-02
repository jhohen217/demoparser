import importlib.util,json,struct,types,unittest
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).with_name('read_legacy_viewmodel_slots_14188_v1.py');s=importlib.util.spec_from_file_location('legacy',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
    def test_real_source_lifetime_is_explicit_and_bounded(self):
        rows=m.lifetimes(json.loads(m.EVENTS.read_text()),1549)
        self.assertTrue(rows);self.assertLessEqual(len(rows),64)
        self.assertTrue(all(r['source_generation']['serial']>=0 for r in rows if r['alive_at_public_tick']))
    def test_checkpoint_same_generation_does_not_invent_reuse(self):
        e={'entity':67,'class_name':'CCSGOViewModel','kind':'create','serial':113,'tick':0}
        cp=dict(e,tick=1,checkpoint=True)
        r=m.lifetimes([e,cp,dict(e,kind='delete',tick=5)],4)[0]
        self.assertTrue(r['alive_at_public_tick']);self.assertEqual(r['source_generation']['serial'],113)
        self.assertFalse(m.lifetimes([e,cp,dict(e,kind='delete',tick=5)],5)[0]['alive_at_public_tick'])
    def test_schema_ancestry_bounds_reject_before_read(self):
        i={'rtti':{'object_suboffset':0,'name':'.?AVC_X@@','hierarchy_rva':'0x100'}}
        rd=types.SimpleNamespace(read=lambda a,n:struct.pack('<IIII',0,0,129,0))
        with self.assertRaisesRegex(ValueError,'cap/bounds'):m.ancestry(rd,i,0x100000,0x1000)
    def test_actual_empty_or_reused_source_slot_never_claims_legacy_type(self):
        a={'index':67,'valid':False,'reason':'slot empty'}
        b={'index':68,'valid':True,'entity':'0x10000','rtti':{'name':'.?AVC_NonModel@@'}}
        c=types.SimpleNamespace(entities=lambda r,s:[],identity=lambda r,s,i,base,z:{67:a,68:b}[i],stable_presentation_audit=lambda *a:(_ for _ in ()).throw(AssertionError('Nonmodel fields forbidden')))
        w=types.SimpleNamespace(census=c)
        with patch.object(m,'ancestry',return_value=['.?AVC_NonModel@@']):
            result=m.sample(None,None,0x100000,0x1000,{},[{'source_index':67},{'source_index':68}],w)
        self.assertEqual(result['legacy_slots'][0]['native_slot_status'],'empty_or_invalid')
        self.assertFalse(result['rows'][0]['base_model_ancestry_qualified']);self.assertNotIn('presentation',result['rows'][0])
        self.assertFalse(result['rows'][0]['weapon_handle_field']['measured']);self.assertFalse(result['rows'][0]['bones']['measured'])
    def test_current_proxy_cap_fails_closed(self):
        c=types.SimpleNamespace(entities=lambda r,s:range(65),identity=lambda r,s,i,b,z:{'index':i,'valid':True,'rtti':{'name':'.?AVC_CS2HudModelArms@@'}})
        with self.assertRaisesRegex(ValueError,'cap exceeded'):m.sample(None,None,0x100000,0x1000,{},[],types.SimpleNamespace(census=c))
if __name__=='__main__':unittest.main()
