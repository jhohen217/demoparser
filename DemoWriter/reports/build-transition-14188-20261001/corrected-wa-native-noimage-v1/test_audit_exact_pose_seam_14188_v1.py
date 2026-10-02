import importlib.util,json,copy,struct,unittest
from pathlib import Path
p=Path(__file__).with_name('audit_exact_pose_seam_14188_v1.py');s=importlib.util.spec_from_file_location('seam',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def fixture():
    h=31883562;t=f'0x{h:08x}';clock={'client_tick':113773,'client_time':1777.703125};pawn={'pawn':{'handle':h,'entity':'0x100000'},'presentation':{'scene':'0x200000','scene_owner':'0x100000'}}
    a={'kind':'capture_start','capture_id':1,'schema':'bonehook.pose.v1','matrix_layout':'row_major_3x4','record_stride':'tick','sampling_policy':'monotonic_max_server_tick_per_full_handle','dedupe_key':'entity_handle,server_tick','stage':m.STAGE,'target_full_handle':t,'target_filter_mode':'full_handle_exact','target_scene_mapped_at_start':True,'bonehook_pose_writer':'off','legacy_spin_writer':'off','active_weapon_snapshot':False,'resident_ag2_requested':False,'stop_after_server_tick':113773}
    r={'kind':'pose','capture_id':1,'entity_handle':h,'entity_handle_hex':t,'entity_index':h&0x7fff,'entity_serial':h>>15,'identity_metadata_status':'stable_before_after','entity_ptr':'0x100000','scene':'0x200000','model':'0x300000','bone_order_sha256':'ab'*32,'server_tick':113773,'demo_time_f32_bits':f"0x{struct.unpack('<I',struct.pack('<f',clock['client_time']))[0]:08x}",'frame_id':42,'bone_count':2,'output_count':2,'incomplete':False,'valid_mask':[3],'transforms':[[1,0,0,0,0,1,0,0,0,0,1,0],[1,0,0,10,0,1,0,0,0,0,1,0]],'stage':m.STAGE}
    b={'kind':'capture_end','capture_id':1,'target_full_handle':t,'target_filter_mode':'full_handle_exact','target_scene_mapped_at_end':True,'resident_ag2_requested':False,'complete':True,'queued_samples':1,'written_samples':1,'target_samples_queued':1,'stop_after_server_tick':113773}
    for k in ['dropped_samples','queue_contention_drops','queue_full_drops','target_unresolved_entities','target_invalid_samples','invalid_samples','write_errors']:b[k]=0
    return [a,r,b],pawn,clock

def encode(rows):return (''.join(json.dumps(r)+'\n' for r in rows)).encode()
class Tests(unittest.TestCase):
    def test_actual_schema_target_clock_owner_complete(self):
        r,p,c=fixture();a=m.admit_stream(encode(r),1,p,c);self.assertTrue(a['all_bones_valid']);self.assertEqual(a['valid_bones'],[0,1])
    def test_partial_validity_preserved_not_all_bones_claim(self):
        r,p,c=fixture();r[1]['valid_mask']=[1];a=m.admit_stream(encode(r),1,p,c);self.assertFalse(a['all_bones_valid']);self.assertEqual(a['valid_bones'],[0])
    def test_wrong_handle_namespace_rejects(self):
        r,p,c=fixture();r[1]['entity_serial']+=1
        with self.assertRaisesRegex(ValueError,'identity split'):m.admit_stream(encode(r),1,p,c)
    def test_allentity_metadata_unqualified_rejects(self):
        r,p,c=fixture();r[1]['identity_metadata_status']='not_exact_target_capture';r[1]['bone_order_sha256']=None
        with self.assertRaisesRegex(ValueError,'bracket'):m.admit_stream(encode(r),1,p,c)
    def test_wrong_owner_and_scene_rejects(self):
        r,p,c=fixture();p['presentation']['scene_owner']='0x400000'
        with self.assertRaisesRegex(ValueError,'owner'):m.admit_stream(encode(r),1,p,c)
    def test_native_tick_time_cutoff_rejects(self):
        for change in ['tick','time','cutoff']:
            r,p,c=fixture()
            if change=='tick':r[1]['server_tick']+=1
            if change=='time':r[1]['demo_time_f32_bits']='0x00000000'
            if change=='cutoff':r[0]['stop_after_server_tick']+=1
            with self.assertRaises(ValueError):m.admit_stream(encode(r),1,p,c)
    def test_every_loss_and_missing_counter_rejects(self):
        for k in ['dropped_samples','queue_contention_drops','queue_full_drops','target_unresolved_entities','target_invalid_samples','invalid_samples','write_errors']:
            for v in [1,None]:
                r,p,c=fixture();r[-1][k]=v
                with self.assertRaisesRegex(ValueError,'loss/invalid'):m.admit_stream(encode(r),1,p,c)
    def test_nonfinite_and_tail_reject(self):
        r,p,c=fixture();r[1]['transforms'][0][0]=float('nan')
        with self.assertRaisesRegex(ValueError,'nonfinite'):m.admit_stream(encode(r),1,p,c)
        r,p,c=fixture()
        with self.assertRaisesRegex(ValueError,'tail'):m.admit_stream(encode(r)[:-1],1,p,c)
    def test_writer_and_ancillary_collection_reject(self):
        for key in ['bonehook_pose_writer','resident_ag2_requested','active_weapon_snapshot']:
            r,p,c=fixture();r[0][key]='on' if key=='bonehook_pose_writer' else True
            with self.assertRaises(ValueError):m.admit_stream(encode(r),1,p,c)
    def test_perbone_translation_frobenius_no_angle_threshold(self):
        r,p,c=fixture();a=m.admit_stream(encode(r),1,p,c);r[1]['transforms'][0][3]=3;r[1]['frame_id']=43;b=m.admit_stream(encode(r),1,p,c);v=m.seam_pair(a,b);self.assertEqual(v['translation_max'],3);self.assertEqual(v['linear3x3_frobenius_delta_per_bone'],[0,0]);self.assertFalse(v['rotation_angle_claim']);self.assertFalse(v['continuity_acceptance'])
    def test_changed_model_boneorder_not_compared(self):
        for key in ['model','bone_order_sha256']:
            r,p,c=fixture();a=m.admit_stream(encode(r),1,p,c);r[1][key]='0x400000' if key=='model' else 'cd'*32;b=m.admit_stream(encode(r),1,p,c)
            with self.assertRaisesRegex(ValueError,'changed'):m.seam_pair(a,b)
if __name__=='__main__':unittest.main(verbosity=2)
