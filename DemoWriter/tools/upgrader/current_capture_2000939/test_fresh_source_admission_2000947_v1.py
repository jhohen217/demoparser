import ast
from pathlib import Path
import unittest
from unittest.mock import patch

from . import validate_recorded_reference_2000947_v1 as admission
from ..port.prove_source_admission_equivalence_2000947_v1 import same_original_shape


class FreshSourceAdmissionTests(unittest.TestCase):
    def fixture(self):
        return dict(schema='native-weapon-idle-control.2000947.v1',state='observations_collected',
            owned_process_closed=True,process_exit_code=0,runtime_unchanged=True,recorded_demo=dict(path='D:/fresh.dem'),
            local_player=dict(pawn_index=421,pawn_wire_handle=421+(3<<14)))

    def test_actual_current_recording_build_is_preserved(self):
        value=self.fixture()
        with patch.object(admission,'pin_demo',return_value=value['recorded_demo']):
            self.assertEqual(admission.validate(value,{})['recording_build'],2000947)

    def test_unclosed_current_source_is_refused(self):
        value=self.fixture();value['owned_process_closed']=False
        with self.assertRaises(ValueError):admission.genuine(value)

    def test_current_extension_keeps_all_other_source_guards(self):
        root=Path(admission.__file__).parent
        self.assertTrue(same_original_shape((root/'validate_recorded_reference_2000946_v2.py').read_text(encoding='utf8'),
                                           Path(admission.__file__).read_text(encoding='utf8')))

    def test_a_sampling_change_is_not_admission_only(self):
        self.assertFalse(same_original_shape('rate = .125','rate = .25'))


if __name__=='__main__':
    unittest.main()
