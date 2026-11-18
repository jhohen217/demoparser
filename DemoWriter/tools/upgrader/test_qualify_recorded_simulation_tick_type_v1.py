import copy
import unittest

from .qualify_recorded_simulation_tick_type_v1 import simulation_tick


class SimulationTickTypeTests(unittest.TestCase):
    def test_sentinel_is_signed_and_float_or_shifted_fields_refuse(self):
        field=dict(declaration=dict(schema_class='C_BaseEntity',field='m_nSimulationTick',offset=0x390,
                                    read_width_bytes=4,loaded_type_word_hex='0x12340000'),
                   raw_hex='ffffffff',i32_candidate=-1)
        self.assertEqual(simulation_tick(field,0x12340000),-1)
        with self.assertRaises(ValueError):simulation_tick(field,0x12340010)
        other=copy.deepcopy(field);other['declaration']['offset']=0x394
        with self.assertRaises(ValueError):simulation_tick(other,0x12340000)
