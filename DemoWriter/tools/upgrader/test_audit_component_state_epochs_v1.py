import struct
import unittest
from .audit_component_state_epochs_v1 import tick_candidate


class ComponentStateEpochTests(unittest.TestCase):
    def field(self,value):return dict(raw_hex=struct.pack('<f',value).hex(),declaration=dict(
        schema_class='C_BaseEntity',field='m_flSimulationTime',offset=0x3b8,read_width_bytes=4))

    def test_declared_rate_names_tick_without_fitting_an_offset(self):
        self.assertEqual(tick_candidate(self.field(2161.921875),1/64),138363)
        self.assertEqual(tick_candidate(self.field(18.515625),1/64),1185)
        self.assertEqual(tick_candidate(self.field(18.515625),1/128),2370)

    def test_nonfinite_fractional_or_wrong_schema_candidates_refuse(self):
        for value in(float('inf'),float('nan'),-.1,.1):
            with self.subTest(value=value),self.assertRaises(ValueError):tick_candidate(self.field(value),1/64)
        field=self.field(1);field['declaration']['offset']=0x3b4
        with self.assertRaises(ValueError):tick_candidate(field,1/64)


if __name__=='__main__':unittest.main()
