import importlib.util,copy,struct,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('body_objects',Path(__file__).with_name('read_body_render_objects_14188_v1.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
BASE=0x180000000;PAWN=0x100000;RC=0x200000;SCENE=0x300000;LIST=0x400000
class Reader:
    def __init__(self):self.memory={};self.reads=[]
    def put(self,a,fmt,v):self.memory[a]=struct.pack('<'+fmt,*v) if isinstance(v,list) else struct.pack('<'+fmt,v)
    def read(self,a,n):self.reads.append((a,n));return self.memory.get(a,b'')[:n]
def fixture(count=2):
    r=Reader();s=m.schema();b=s['C_BaseEntity']['fields'];n=s['CGameSceneNode']['fields'];sk=s['CSkeletonInstance']['fields'];mo=s['CModelState']['fields']
    for a,v in [(PAWN+b['m_pRenderComponent'],RC),(PAWN+b['m_pGameSceneNode'],SCENE),(RC,BASE+0x1acb2c8),(BASE+0x1acb2c8-8,BASE+0x1eb92b8),(RC+8,PAWN),(RC+0x40,LIST),(SCENE,BASE+0x1acae48),(BASE+0x1acae48-8,BASE+0x1eb8f60),(SCENE+n['m_pOwner'],PAWN)]:r.put(a,'Q',v)
    r.put(RC+0x38,'i',count);r.put(RC+0x58,'B',1);r.put(RC+0xa8,'B',1);r.put(SCENE+n['m_bDormant'],'B',0);r.put(SCENE+sk['m_modelState']+mo['m_MeshGroupMask'],'Q',1);r.put(SCENE+n['m_nodeToWorld'],'12f',[1,0,0,0,0,1,0,0,0,0,1,0])
    for i in range(count):p=0x500000+i*0x1000;r.put(LIST+i*8,'Q',p);r.put(p+0x48,'B',2)
    ident={'valid':True,'index':298,'handle':31883562,'entity':hex(PAWN),'rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
    return r,ident
def capture(r,i,clock=None,resolve=None,cap=8):return m.snapshot(r,i,BASE,m.CLIENT,resolve or (lambda _:copy.deepcopy(i)),clock or (lambda:{'pointer':1,'client_time':1.5,'client_tick':113773,'client_frame':1}),cap)
class Tests(unittest.TestCase):
    def test_current_exact_vt_col_owner_two_objects_and_schema_derived_mask(self):
        r,i=fixture();d=capture(r,i);self.assertTrue(d['structure_equal']);self.assertTrue(d['after']['combined_nonzero']);self.assertEqual([o['combined_visibility_bit1'] for o in d['after']['objects']],[True,True]);self.assertEqual(d['after']['mesh_group_mask'],1);self.assertFalse(d['acceptance'])
    def test_blocked_a8_and_object_bit_retained_not_repaired(self):
        r,i=fixture();r.put(RC+0xa8,'B',0);r.put(0x500048,'B',1);d=capture(r,i);self.assertFalse(d['after']['combined_nonzero']);self.assertFalse(d['after']['objects'][0]['combined_visibility_bit1']);self.assertEqual(d['after']['objects'][0]['flags_plus48_u8'],1)
    def test_mutable_flags_can_change_without_claiming_structure_change(self):
        r,i=fixture();calls=0
        def clock():
            nonlocal calls
            calls+=1
            if calls==2:r.put(RC+0xa8,'B',0)
            return {'pointer':1,'client_time':1.5,'client_tick':113773,'client_frame':calls}
        d=capture(r,i,clock);self.assertTrue(d['structure_equal']);self.assertFalse(d['mutable_bytes_equal']);self.assertTrue(d['before']['combined_nonzero']);self.assertFalse(d['after']['combined_nonzero'])
    def test_changed_object_structure_is_not_qualified(self):
        r,i=fixture();calls=0
        def clock():
            nonlocal calls
            calls+=1
            if calls==2:r.put(RC+0x38,'i',1)
            return {'pointer':1,'client_time':1.5,'client_tick':113773,'client_frame':calls}
        self.assertFalse(capture(r,i,clock)['structure_equal'])
    def test_wrong_component_type_never_reads_object_layout(self):
        r,i=fixture();r.put(RC,'Q',BASE+0x123450);r.put(BASE+0x123450-8,'Q',BASE+0x123400)
        with self.assertRaisesRegex(ValueError,'CRenderComponent'):capture(r,i)
        self.assertNotIn((RC+0x38,4),r.reads)
    def test_wrong_owner_or_scene_type_rejected(self):
        for field in ['owner','scene']:
            r,i=fixture();r.put(RC+8 if field=='owner' else SCENE,'Q',PAWN+0x1000 if field=='owner' else BASE+0x123450)
            if field=='scene':r.put(BASE+0x123450-8,'Q',BASE+0x123400)
            with self.assertRaises(ValueError):capture(r,i)
    def test_final_full_identity_serial_change_rejected(self):
        r,i=fixture();calls=0
        def resolve(_):
            nonlocal calls
            calls+=1;x=copy.deepcopy(i)
            if calls>1:x['handle']+=32768
            return x
        with self.assertRaisesRegex(ValueError,'Final full'):capture(r,i,resolve=resolve)
    def test_cursor_movement_rejects_frame_progress_does_not(self):
        r,i=fixture();calls=0
        def clock():
            nonlocal calls
            calls+=1;return {'pointer':1,'client_time':1.5,'client_tick':113773+calls,'client_frame':calls}
        with self.assertRaisesRegex(ValueError,'Held cursor'):capture(r,i,clock)
    def test_truncated_list_never_reads_more_than_eight(self):
        r,i=fixture(10);d=capture(r,i);self.assertTrue(d['after']['list_truncated']);self.assertEqual(len(d['after']['objects']),8);self.assertNotIn((LIST+8*8,8),r.reads)
    def test_invalid_cap_handle_and_client_before_reads(self):
        for cap in [0,9,True]:
            r,i=fixture()
            with self.assertRaises(ValueError):capture(r,i,cap=cap)
            self.assertFalse(r.reads)
        r,i=fixture();i['handle']=0xffffffff
        with self.assertRaises(ValueError):capture(r,i)
        self.assertFalse(r.reads)
if __name__=='__main__':unittest.main(verbosity=2)
