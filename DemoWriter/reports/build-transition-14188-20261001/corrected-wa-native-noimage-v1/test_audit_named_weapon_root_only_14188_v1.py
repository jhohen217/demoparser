import importlib.util, json, unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
HELPER=HERE/'audit_named_weapon_root_only_14188_v1.py'
FIXTURE=Path('C:/demoparser/DemoWriter/.scratch/attachment22-current76277-prepared/Awp326Direct1549-r0-weapon-0-clock-observation.json')
MODEL=HERE/'attachment-model-orders-14188-awp-defaultct-v1.json'
PLAN=HERE/'attachment22-candidate-plan-v2.json'
BEFORE=Path('C:/demoparser/DemoWriter/.scratch/attachment22-current76277-prepared/Awp326Direct1549-r0-before.json')
spec=importlib.util.spec_from_file_location('root_only_weapon_metric_tests',HELPER)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

class RootOnlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.models=mod.models(MODEL)
        plan=json.loads(PLAN.read_text(encoding='utf-8'))
        cls.name=plan['samples'][0]['weapon_model']
        cls.actor_before=json.loads(BEFORE.read_text(encoding='utf-8'))
        if len([m for m in cls.models if m['model']==cls.name])!=1: raise AssertionError('Scheduled weapon model is not unique in current asset proof')
        if cls.actor_before['target']['active']['presentation']['scene_model_name']!=cls.name: raise AssertionError('Actual before-read active model differs from schedule')
        if cls.actor_before['target']['active']['identity']['handle']!=cls.raw['row']['entity_handle']: raise AssertionError('Actual captured full handle differs from pre-capture active identity')
    def fresh(self):
        value=json.loads(json.dumps(self.raw)); row={'presentation':{'scene_model_name':self.name}}
        return value,row
    def test_actual22_invalid_unused_bone_retains_raw_mask_and_qualifies_only_weapon_root(self):
        value,row=self.fresh();result=mod.qualify_capture(value,row,self.models)
        self.assertTrue(result['qualified']);self.assertFalse(result['all_bones_valid_original'])
        self.assertEqual(result['valid_mask_words_u32'],[3]);self.assertEqual(result['required_named_root_index'],0)
        self.assertEqual(result['invalid_bone_indices'],[2]);self.assertEqual(value['all_bones_valid'],self.raw['all_bones_valid'])
        self.assertEqual(len(result['root_world_3x4']),12)
    def test_invalid_required_weapon_root_rejects(self):
        value,row=self.fresh();value['row']['valid_mask'][0]&=~1
        with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)
        value,row=self.fresh();value['row']['transforms'][0]=float('nan')
        with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)
    def test_changed_bone_order_and_wrong_model_reject(self):
        for mutate in (lambda v:v['row'].__setitem__('bone_order_sha256','0'*64),
                       lambda v:v.__setitem__('row',{**v['row'],'bone_order_sha256':'0'*64})):
            value,row=self.fresh();mutate(value)
            with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)
        value,row=self.fresh();row['presentation']['scene_model_name']='weapons/models/awp/weapon_snip_awp.vmdl'
        with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)
    def test_body_and_malformed_mask_never_use_exception(self):
        value,row=self.fresh();row['pawn']={'index':326}
        with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)
        value,row=self.fresh();value['row']['valid_mask']=[True]
        with self.assertRaises(ValueError):mod.qualify_capture(value,row,self.models)

if __name__=='__main__':unittest.main()
