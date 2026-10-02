import copy,importlib.util,unittest
from pathlib import Path
p=Path(__file__).with_name('audit_named_bone_weapon_14188_v1.py')
s=importlib.util.spec_from_file_location('bone_only_test_api',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)

def transform(x,y=0,z=0):return [1,0,0,x,0,1,0,y,0,0,1,z]
def fixture():
    def pose(handle,model,transforms):
        return {'all_bones_valid':True,'original_strict_admission':False,'row':{
            'entity_handle':handle,'scene':hex(0x100000+handle*0x1000),'model':model,
            'bone_order_sha256':'ab'*32,'bone_count':len(transforms),'server_tick':100,
            'demo_time_f32_bits':'0x3fc80000','frame_id':10+handle,
            'valid_mask':[(1<<len(transforms))-1],'transforms':transforms}}
    body=pose(1,'0x200000',[transform(0),transform(10),transform(20)])
    weapons=[]
    for handle,item,position in [(2,9,21),(3,42,10)]:
        weapons.append({'pose':pose(handle,hex(0x200000+handle*0x1000),[transform(position)]),
            'model':'awp' if item==9 else 'knife','identity':{'handle':handle},
            'econ_identity':{'item_definition_index':item,'subclass_id':handle}})
    manifest=[{'model':'sas','names':list(m.BODY_BONES),'bone_order_sha256':'ab'*32},
        *[{'model':name,'names':['weapon'],'bone_order_sha256':'ab'*32} for name in ('awp','knife')]]
    return body,copy.deepcopy(body),weapons,manifest

class Tests(unittest.TestCase):
    def test_named_bone_local_relations_with_inactive_awp_active_knife(self):
        a,b,w,models=fixture();result=m.audit_group(a,b,'sas',w,3,models)
        self.assertEqual(result['weapons'][0]['relative_to_named_body_bone_after']['jiggle_primary'],transform(1))
        self.assertEqual(result['weapons'][1]['relative_to_named_body_bone_after']['wpn'],transform(0))
        self.assertFalse(result['weapons'][0]['active']);self.assertTrue(result['weapons'][1]['active'])
        self.assertFalse(result['HLAE_API_called']);self.assertFalse(result['physical_attachment_acceptance'])
    def test_world_translation_does_not_change_local_relation(self):
        a,b,w,models=fixture();reference=m.audit_group(a,b,'sas',w,3,models)
        for pose in (a,b,*[x['pose'] for x in w]):
            for matrix in pose['row']['transforms']:
                for index,offset in ((3,1000),(7,-200),(11,50)):matrix[index]+=offset
        moved=m.audit_group(a,b,'sas',w,3,models)
        for before,after in zip(reference['weapons'],moved['weapons']):
            self.assertEqual(before['relative_to_named_body_bone_after'],after['relative_to_named_body_bone_after'])
    def test_callback_clock_and_body_identity_mismatch_rejected(self):
        for key,value in [('server_tick',101),('demo_time_f32_bits','0x3fc80001'),('scene','0x900000')]:
            a,b,w,models=fixture();b['row'][key]=value
            with self.assertRaises(ValueError):m.audit_group(a,b,'sas',w,3,models)
        a,b,w,models=fixture();w[0]['pose']['row']['demo_time_f32_bits']='0x3fc80001'
        with self.assertRaisesRegex(ValueError,'callback clock'):m.audit_group(a,b,'sas',w,3,models)
    def test_weapon_identity_active_uniqueness_and_incomplete_rejected(self):
        for mutation in ('identity','duplicate','active','incomplete'):
            a,b,w,models=fixture()
            if mutation=='identity':w[0]['identity']['handle']=9
            elif mutation=='duplicate':w.append(copy.deepcopy(w[0]))
            elif mutation=='active':w=w[:1]
            else:w[0]['pose']['all_bones_valid']=False
            with self.assertRaises(ValueError):m.audit_group(a,b,'sas',w,3,models)
    def test_missing_named_bone_wrong_order_and_invalid_matrix_rejected(self):
        for mutation in ('missing','order','matrix'):
            a,b,w,models=fixture()
            if mutation=='missing':models[0]['names'][2]='different'
            elif mutation=='order':w[0]['pose']['row']['bone_order_sha256']='cd'*32
            else:w[0]['pose']['row']['transforms'][0][0]=float('nan')
            with self.assertRaises(ValueError):m.audit_group(a,b,'sas',w,3,models)

if __name__=='__main__':unittest.main(verbosity=2)
