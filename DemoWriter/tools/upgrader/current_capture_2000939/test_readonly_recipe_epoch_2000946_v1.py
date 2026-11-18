import copy
import hashlib
import unittest
from .readonly_recipe_epoch_2000946_v1 import annotate,IDENTITY_KEYS
from .capture_readonly_pose_stream_2000946_v1 import retryable_pose_error


def inputs():
    clock=dict(pointer=123,frame_candidate=10,tick_candidate=20,time_candidate=.3125)
    actor={k:1 for k in IDENTITY_KEYS}
    actor.update(pawn={'records':[[1,2,3]]},weapon={'records':[[4,5,6]]},raw_clock=dict(clock),after_clock=dict(clock),
        graph_fields=dict(m_nAnimationAlgorithm=2,m_nSerializePoseRecipeVersionAG2=65539,m_nSerializePoseRecipeAG2ActiveSlot=3))
    wire=dict(two_pass_equal=True,vector_data_read=True,before_clock=dict(clock),after_clock=dict(clock),
        version=65539,candidate_dynamic_data_hex='01020304',dynamic_header_u32=[4,0,0,0,4,0],dynamic_container_layout_qualified=False)
    return actor,copy.deepcopy(actor),wire,copy.deepcopy(wire),clock


class RecipeEpochTests(unittest.TestCase):
    def test_only_temporal_bracket_failures_use_existing_bounded_retry(self):
        for change in ('clock','pose'):
            values=inputs()
            if change=='clock':values[-1]['frame_candidate']+=1
            else:values[1]['pawn']['records'][0][0]+=1
            with self.assertRaises(ValueError)as caught:annotate(*values)
            self.assertTrue(retryable_pose_error(caught.exception))
        values=inputs();values[2]['version']=values[3]['version']=2
        with self.assertRaises(ValueError)as caught:annotate(*values)
        self.assertFalse(retryable_pose_error(caught.exception))

    def test_exact_bytes_survive_without_mutating_native_fields_or_claiming_bone_epoch(self):
        values=inputs();before=copy.deepcopy(values);result=annotate(*values)
        self.assertEqual(values,before);meta=result['graph_fields']['_observed_recipe_wire']
        self.assertEqual(meta['data_hex'],'01020304')
        self.assertEqual(meta['sha256'],hashlib.sha256(bytes.fromhex('01020304')).hexdigest().upper())
        self.assertFalse(meta['bone_evaluation_epoch_qualified']);self.assertFalse(meta['native_graph_member'])

    def test_clock_identity_pose_and_recipe_changes_refuse(self):
        for kind in ('clock','identity','pose','wire','version','size','collision'):
            values=inputs();first,second,w1,w2,clock=values
            if kind=='clock':clock['frame_candidate']+=1
            elif kind=='identity':second['active_weapon_wire_handle']+=1
            elif kind=='pose':second['pawn']['records'][0][0]+=1
            elif kind=='wire':w2['candidate_dynamic_data_hex']='01020305'
            elif kind=='version':w1['version']=w2['version']=2
            elif kind=='size':w1['dynamic_header_u32'][0]=w2['dynamic_header_u32'][0]=3
            else:first['graph_fields']['_observed_recipe_wire']={};second['graph_fields']['_observed_recipe_wire']={}
            with self.subTest(kind=kind),self.assertRaises(ValueError):annotate(*values)


if __name__=='__main__':unittest.main()
