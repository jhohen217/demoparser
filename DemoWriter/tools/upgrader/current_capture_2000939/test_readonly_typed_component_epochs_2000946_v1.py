import copy
from pathlib import Path
import unittest
from unittest.mock import patch
from .readonly_typed_component_epochs_2000946_v1 import TypedComponentReader,ComponentEpochReader


class TypedComponentReaderTests(unittest.TestCase):
    def test_failed_type_admission_closes_the_owned_read_handle(self):
        with patch.object(ComponentEpochReader,'__init__',return_value=None),\
             patch('tools.upgrader.current_capture_2000939.readonly_typed_component_epochs_2000946_v1.inspect_types',side_effect=ValueError('wrong primitive')),\
             patch.object(TypedComponentReader,'close')as close:
            with self.assertRaisesRegex(ValueError,'wrong primitive'):TypedComponentReader(object(),proof_path=Path('unused'))
            close.assert_called_once()

    def test_type_binding_preserves_native_fields_and_does_not_claim_bone_time(self):
        reader=TypedComponentReader.__new__(TypedComponentReader);reader.primitive_proof={'sha256':'A'*64}
        actor=dict(graph_fields={'m_nAnimationAlgorithm':2});before=copy.deepcopy(actor)
        with patch.object(ComponentEpochReader,'_recipe_bracket',return_value=actor):
            result=reader._recipe_bracket(actor)
            self.assertEqual(actor,before)
            proof=result['graph_fields']['_simulation_time_primitive']
            self.assertTrue(proof['primitive_representation_qualified']);self.assertFalse(proof['bone_evaluation_timestamp_qualified'])
            self.assertFalse(proof['native_graph_member'])
            actor['graph_fields']['_simulation_time_primitive']={}
            with self.assertRaises(ValueError):reader._recipe_bracket(actor)


if __name__=='__main__':unittest.main()
