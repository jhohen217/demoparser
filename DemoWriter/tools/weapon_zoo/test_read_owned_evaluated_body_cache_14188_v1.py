import importlib.util, json, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name('read_owned_evaluated_body_cache_14188_v1.py')
spec = importlib.util.spec_from_file_location('body_cache_v1_test_module', SOURCE)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class BodyOnlyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema, cls.models, cls.pins = mod.verify()
        cls.demo = mod.full.ROOT / '.scratch/systemic-body-state-198f-v1/generated-body-state.dem'
        cls.provenance_path = mod.full.ROOT / '.scratch/cache-classids-6b61-offline-v1/class-id-provenance.json'
        cls.provenance = json.loads(cls.provenance_path.read_text())
        cls.binding = json.loads((mod.full.ROOT / '.scratch/systemic-body-native-gate-v1/Awp326Direct1549-r0-before.json').read_text())
        cls.actor = next(x for x in cls.binding['after']['player_pawns'] if x['pawn']['index'] == 326)
        cls.dem_actor = next(x for x in cls.provenance['target']['entities'] if x['role'] == 'pawn')
        cls.model = next(x for x in cls.models if x['model'] == mod.full.base.SAS_MODEL)

    def contract(self):
        handle = self.actor['pawn']['handle']
        body = {'entity':326,'serial':self.dem_actor['serial'],'class_id':self.dem_actor['class_id'],'full_handle':handle,
                'model':mod.full.base.SAS_MODEL,'manifest_bone_count':94,
                'bone_order_sha256':self.model['bone_order_sha256']}
        return {'schema':'evaluated-pose-cache-contract.14188.v1','phase':mod.full.PHASE,
                'acceptance':False,'pins':{str(self.demo):mod.full.sha(self.demo)},
                'demo':{'path':str(self.demo),'sha256':mod.full.sha(self.demo)},
                'public_tick':1549,'body':body}

    def test_live_candidate_body_contract_uses_exact_generation_and_shipped_order(self):
        row = mod.body_contract(self.contract(), self.models)
        self.assertEqual(row['full_handle'], self.actor['pawn']['handle'])
        self.assertEqual(row['serial'], 689)

    def test_boolean_class_id_is_not_a_typed_dem_identity(self):
        contract = self.contract(); contract['body']['class_id'] = True
        with self.assertRaisesRegex(ValueError, 'Invalid typed DEM class id provenance'):
            mod.body_contract(contract, self.models)

    def test_stale_generation_fails_before_any_process_reader_is_opened(self):
        contract = self.contract(); contract['body']['serial'] -= 1
        with self.assertRaisesRegex(ValueError, 'Native full generation differs'):
            mod.body_contract(contract, self.models)

    def test_body_only_contract_does_not_claim_weapon_qualification(self):
        contract = self.contract()
        row = mod.body_contract(contract, self.models)
        self.assertNotIn('weapons', row)
        self.assertNotIn('active_weapon_full_handle', row)

    def test_sampler_rereads_body_chain_after_last_bone_and_rejects_generation_change(self):
        contract=self.contract(); body=mod.body_contract(contract,self.models)
        before={'scene':'0x1000','identity':{'handle':body['full_handle']},'model':body['model']}
        changed={'scene':'0x1000','identity':{'handle':body['full_handle']+1},'model':body['model']}
        calls=[]
        original_sample=mod.full.scalar.sample_pawn
        original_cache=mod.full.cache_pass
        try:
            def fake_sample(*args):
                calls.append('chain')
                return before if calls.count('chain')==1 else changed
            def fake_cache(reader,scene,count,indices):
                calls.append(('cache',count,len(indices),indices[-1]))
                return {'all_bones_valid':True,'raw_entries':{str(i):'00'*32 for i in indices}}
            mod.full.scalar.sample_pawn=fake_sample
            mod.full.cache_pass=fake_cache
            with self.assertRaisesRegex(ValueError,'Body identity/model/scene changed'):
                mod.sample_body(object(),1,2,3,{},body)
        finally:
            mod.full.scalar.sample_pawn=original_sample
            mod.full.cache_pass=original_cache
        self.assertEqual(calls,['chain',('cache',94,94,93),'chain'])

    def test_sampler_collects_all_94_indices_before_comparing_identity(self):
        contract=self.contract(); body=mod.body_contract(contract,self.models)
        identity={'scene':'0x1000','identity':{'handle':body['full_handle']},'model':body['model']}
        calls=[]; original_sample=mod.full.scalar.sample_pawn; original_cache=mod.full.cache_pass
        try:
            mod.full.scalar.sample_pawn=lambda *args: identity
            def fake_cache(reader,scene,count,indices):
                calls.append((count,list(indices)))
                return {'all_bones_valid':True,'raw_entries':{str(i):'00'*32 for i in indices}}
            mod.full.cache_pass=fake_cache
            result=mod.sample_body(object(),1,2,3,{},body)
        finally:
            mod.full.scalar.sample_pawn=original_sample;mod.full.cache_pass=original_cache
        self.assertEqual(calls,[(94,list(range(94)))])
        self.assertFalse(result['weapon_roots_sampled'])

if __name__ == '__main__': unittest.main()
