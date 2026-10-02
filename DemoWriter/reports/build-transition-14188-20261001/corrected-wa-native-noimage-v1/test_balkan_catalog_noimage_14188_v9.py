"""Production current Balkan prerequisites and full unchanged 24-sample flow."""
import copy,importlib.util,sys,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
def load(file,name):
    s=importlib.util.spec_from_file_location(name,HERE/file);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
a=load('audit_native_presentation_14188_v2.py','balkan_auditor_actual');old=load('audit_native_presentation_14188_v1.py','balkan_old_auditor');fixture=load('test_native_presentation_14188_v1.py','balkan_fixture');n=load('run_corrected_combined_noimage_14188_v9.py','balkan_noimage_actual');builder=load('build_balkan_catalog_noimage_14188_v9.py','balkan_builder')
MODEL='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
def balkan(r):
    p=next(x for x in r['after']['player_pawns'] if x['pawn']['index']==213);p['presentation']['scene_model_name']=MODEL;return r
class Tests(unittest.TestCase):
    def test_current_vpk_exact86_group_digest_no_remap(self):
        cat=a.assets();row=cat['body_models'][MODEL];self.assertEqual(row['thirdperson_group_bits'],3);self.assertEqual(row['firstperson_group_bits'],12);self.assertEqual(row['ref_mesh_group_masks'],[3,1,4,12]);self.assertEqual(row['bone_count'],86);self.assertTrue(row['no_model_remap']);self.assertEqual(row['bone_names'].index('wpn'),24);self.assertEqual(row['bone_order_sha256'],'b3d7046b278c307f6b36a87b48ec9b61412891d9eb561c8cb767912dbec359e2');self.assertGreater(len(a.verify_asset_inputs()),10)
    def test_actual_old_catalog_omission_and_new_exact213_body_acceptance(self):
        r=balkan(fixture.fixture());self.assertFalse(old.audit(r)['all10_CPU_body_prerequisites_pass']);v=a.audit(r);self.assertTrue(v['all10_CPU_body_prerequisites_pass']);self.assertFalse(v['acceptance']);self.assertEqual(v['GPU_visibility'],'unproven');self.assertFalse(v['actual_body_sceneobject_identified'])
    def test_firstperson_only_or_missing_visibility_still_rejects(self):
        for mode in ('mask','combined','objects'):
            r=balkan(fixture.fixture());p=next(x for x in r['after']['player_pawns'] if x['pawn']['index']==213);obs=next(x for x in r['render_object_observations'] if x['source_pawn']==213)['observation']
            if mode=='mask':p['presentation']['mesh_group_mask']=4
            for key in ['before','after']:
                if mode=='mask':obs[key]['mesh_group_mask']=4
                if mode=='combined':obs[key]['combined_nonzero']=False
                if mode=='objects':obs[key]['objects'][0]['combined_visibility_bit1']=False;obs[key]['objects'][1]['combined_visibility_bit1']=False
            self.assertFalse(a.audit(r)['all10_CPU_body_prerequisites_pass'])
    def test_other_assets_unchanged_and_unknown_model_not_aliased(self):
        before=old.assets();after=a.assets()
        for key in ['knife_variants','m4s_exact_identity_branch']:self.assertEqual(before[key],after[key])
        for key,value in before['body_models'].items():self.assertEqual(value,after['body_models'][key])
        r=balkan(fixture.fixture());next(x for x in r['after']['player_pawns'] if x['pawn']['index']==213)['presentation']['scene_model_name']=MODEL.replace('variantg','variantf');self.assertFalse(a.audit(r)['all10_CPU_body_prerequisites_pass'])
    def test_exact_additive_transform_and_unchanged_execute(self):
        oldfile=HERE/'run_corrected_combined_noimage_14188_v8.py';newfile=Path(n.__file__);self.assertEqual(n.sha(oldfile),builder.NOIMAGE8);self.assertEqual(builder.transform_noimage(oldfile.read_text(),n.sha(HERE/'audit_native_presentation_14188_v2.py')),newfile.read_text());marker='def execute(';self.assertEqual(oldfile.read_text().split(marker,1)[1].replace('corrected-combined-noimage-run.14188.v8','corrected-combined-noimage-run.14188.v9'),newfile.read_text().split(marker,1)[1])
    def test_actual_fullflow24_samples_including_balkan_preserves_endpoint_seeks_closure(self):
        flow=load('test_noimage_fullflow_startup_14188_v8.py','balkan_external_flow');f=flow.f.f;f.m=n;f.real_load=n.load;f.real_sha=n.sha;original=f.native_fixture;f.native_fixture=lambda expected,target:balkan(original(expected,target))
        r,events,error=f.Flow().run_flow();self.assertIsNone(error,repr(error));self.assertEqual(r['schema'],'corrected-combined-noimage-run.14188.v9');self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0);self.assertTrue(r['full_playback']['pass']);self.assertEqual(len(r['checkpoints']),5);self.assertEqual(r['presentation_verdict']['snapshot_count'],24);self.assertTrue(r['presentation_verdict']['pass']);self.assertEqual(r['first_load_resume']['actual_initial_tick'],6)
        commands,qualified=events[-1][1:];self.assertEqual(qualified,[True]);self.assertEqual(len([c for c in commands if 'demo_resume' in c]),1)
if __name__=='__main__':unittest.main(verbosity=2)
