import hashlib
import unittest
from .audit_native_recipe_epochs_v1 import match_recipe,header_value


def sample(data=b'1234',label=10,handle=123):
    return dict(demo_label=label,client_tick=99,active_weapon_wire_handle=handle,graph_fields={
        '_observed_recipe_wire':dict(schema='paired-resident-recipe-observation.2000946.v1',data_hex=data.hex(),bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest().upper(),version=65539,active_slot=2,native_graph_member=False,
        full_recipe_and_pose_bracket_equal=True,bone_evaluation_epoch_qualified=False)})
def state(t,data=b'1234',handle=123):return dict(tick=t,server_tick=t+100,data=data,version=65539,active_slot=2,active_wire_handle=handle)


class RecipeEpochAuditTests(unittest.TestCase):
    def test_actual_signed_version_and_vector_length_records_are_distinct(self):
        self.assertEqual(header_value('bytes',dict(field_name='<vector length>',value='U32(40)')),40)
        self.assertEqual(header_value('version',dict(field_name='CBaseAnimGraphController.m_nSerializePoseRecipeVersionAG2',value='I32(65538)')),65538)
        for name,row in [('version',dict(field_name='X.m_nSerializePoseRecipeVersionAG2',value='U32(65538)')),
                         ('bytes',dict(field_name='X.m_SerializePoseRecipeAG2Dynamic',value='U32(40)'))]:
            with self.assertRaises(ValueError):header_value(name,row)

    def test_exact_lookup_records_differences_without_rewriting_labels(self):
        row=sample();result=match_recipe(row,[state(11),state(12,b'4321')])
        self.assertEqual(result['matched_packet_labels'],[11]);self.assertEqual(result['measured_label_differences'],[1])
        self.assertEqual(result['offset_applied'],0);self.assertEqual(row['demo_label'],10)
        self.assertTrue(result['resident_identity_binding_unambiguous']);self.assertFalse(result['bone_evaluation_epoch_qualified'])

    def test_held_recipe_does_not_invent_unique_packet_or_hide_weapon_ambiguity(self):
        result=match_recipe(sample(),[state(10),state(11)])
        self.assertEqual(result['classification'],'exact_recipe_held_epoch');self.assertEqual(result['matched_packet_labels'],[10,11])
        self.assertEqual(match_recipe(sample(),[state(10),state(11,handle=456)])['classification'],'exact_recipe_ambiguous_held_epoch')
        self.assertEqual(match_recipe(sample(),[state(11,handle=456)])['classification'],'exact_recipe_native_held_disagrees')

    def test_every_byte_slot_and_version_must_match(self):
        for other in [state(10,b'1235'),dict(state(10),version=2),dict(state(10),active_slot=3)]:
            self.assertEqual(match_recipe(sample(),[other])['classification'],'no_exact_recipe_epoch')
        row=sample();row['graph_fields']['_observed_recipe_wire']['sha256']='0'*64
        with self.assertRaises(ValueError):match_recipe(row,[state(10)])


if __name__=='__main__':unittest.main()
