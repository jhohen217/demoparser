"""CPU comparisons of actual closed matrix artifacts; no external actions."""
import copy,importlib.util,math,pathlib,unittest
from unittest.mock import patch
P=pathlib.Path(__file__).with_name('compare_matched_wb326_attachment_14188_v1.py')
S=importlib.util.spec_from_file_location('matched_comparator_test_target',P)
M=importlib.util.module_from_spec(S);S.loader.exec_module(M)

class ActualComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest=M.metric.models(M.MODEL)
        cls.base=M.ROOT/'.scratch/attachment30-current76277-prepared'
        cls.ref=M.ROOT/'.scratch/matched-wb326-reference-current76277-root-v2'
        cls.bp=M.HERE/'attachment30-candidate-plan-v1.json'
        cls.rp=M.ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/matched-wb326-reference-root-plan-v3.json'
        cls.add=cls.ref/'closure-addendum-v1.json'
        cls.a,cls.names,cls.base_pins,cls.base_close=M.load_run(cls.base,cls.bp,M.sha(cls.base/'attachment-validation-receipt.json'),1549,326,cls.manifest)
        cls.b,_,cls.ref_pins,cls.ref_close=M.load_run(cls.ref,cls.rp,M.sha(cls.ref/'attachment-validation-receipt.json'),6988,165,cls.manifest,cls.add,M.sha(cls.add))

    def test_actual_raw_group_reproduction_and_zero_self_residual(self):
        self.assertEqual((len(self.a),len(self.b),len(self.names)),(2,2,94))
        self.assertEqual(sum(p['path'].endswith('.jsonl') for p in self.base_pins),14)
        pairs=M.compare([self.a[0]],[self.a[0]],self.names)
        for x in pairs[0]['body94_root_normalized_residuals']:
            # Different held before/after samples are not assumed identical.
            self.assertTrue(math.isfinite(x['translation']['rms']))
        self.assertEqual(pairs[0]['body94_root_normalized_residuals'][0]['translation']['max'],0)
        knives=[w for w in pairs[0]['weapons'] if w['geometry'][3]==42]
        self.assertEqual(knives[0]['left_valid_mask_words_u32'],[3])
        self.assertEqual(knives[0]['left_invalid_bone_indices'],[2])
        self.assertTrue(knives[0]['left_incomplete_weapon_skeleton'])
        M.compare(self.a,self.b,self.names) # exact five geometry/active roles across real captures

    def test_common_world_translation_cancels_in_local_coordinates(self):
        a=[1.,0.,0.,4.,0.,1.,0.,7.,0.,0.,1.,9.]
        b=[1.,0.,0.,10.,0.,1.,0.,20.,0.,0.,1.,30.]
        aa=copy.deepcopy(a);bb=copy.deepcopy(b)
        for index,shift in zip((3,7,11),(100.,-73.,22.)):
            aa[index]+=shift;bb[index]+=shift
        self.assertEqual(M.metric.metric.relative(a,b),M.metric.metric.relative(aa,bb))

    def test_missing_addendum_cannot_promote_original_failed_closure(self):
        with self.assertRaisesRegex(ValueError,'Normally closed'):
            M.load_run(self.ref,self.rp,M.sha(self.ref/'attachment-validation-receipt.json'),6988,165,self.manifest)
        self.assertFalse(self.ref_close['original_closed'])
        self.assertTrue(self.ref_close['recovered_closed'])

    def test_abnormal_or_foreign_owned_recovery_rejected(self):
        original=M.read
        for key,value in [('original_owned_exit_code',3221225477),('owned_pid',1)]:
            def changed(path):
                v=original(path)
                if pathlib.Path(path)==self.add:v[key]=value
                return v
            with patch.object(M,'read',changed),self.assertRaises(ValueError):
                M.load_run(self.ref,self.rp,M.sha(self.ref/'attachment-validation-receipt.json'),6988,165,self.manifest,self.add,M.sha(self.add))

    def test_observation_clock_mutation_rejected_against_actual_raw_stream(self):
        original=M.read
        def changed(path):
            v=original(path)
            if pathlib.Path(path).name.endswith('weapon-0-clock-observation.json'):v['row']['server_tick']+=1
            return v
        with patch.object(M,'read',changed),self.assertRaisesRegex(ValueError,'actual single raw callback'):
            M.load_run(self.base,self.bp,M.sha(self.base/'attachment-validation-receipt.json'),1549,326,self.manifest)

    def test_wrong_role_model_and_required_root_reject(self):
        for changed_index in (0,5):
            bad=copy.deepcopy(self.b);old=next(iter(bad[0]['weapons']));new=list(old);new[changed_index]='wrong' if changed_index==0 else not new[changed_index]
            bad[0]['weapons'][tuple(new)]=bad[0]['weapons'].pop(old)
            with self.assertRaisesRegex(ValueError,'Matched inventory'):M.compare([self.a[0]],[bad[0]],self.names)
        p=M.read(self.base/'Awp326Direct1549-r0-weapon-0-clock-observation.json');p['row']['valid_mask'][0]&=~1
        knife=next(m for m in self.manifest if m['model'].endswith('knife_ct.vmdl')) if any(m['model'].endswith('knife_ct.vmdl') for m in self.manifest) else next(w for w in M.read(self.base/'Awp326Direct1549-r0-measurements.json')['weapons'] if w['active'])
        model=knife['model']
        with self.assertRaisesRegex(ValueError,'Required named weapon root'):M.metric.qualify_capture(p,{'presentation':{'scene_model_name':model}},self.manifest)
        with self.assertRaises(ValueError):M.metric.metric.matrix([float('nan')]*12)

    def test_output_existing_or_outside_scratch_refuses(self):
        for p in (self.base/'attachment-validation-receipt.json',M.ROOT/'reports/must-not-write.json',pathlib.Path('D:/must-not-write.json')):
            with self.assertRaises(ValueError):M.safe_output(p)

if __name__=='__main__':unittest.main()
