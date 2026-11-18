import struct
import unittest
from .qualify_component_identity_epoch_v1 import precise_tick,window_coverage


class FrozenComponentIdentityTests(unittest.TestCase):
    def field(self,v):return dict(raw_hex=struct.pack('<f',v).hex(),declaration=dict(schema_class='C_BaseEntity',field='m_flSimulationTime',offset=0x3b8,read_width_bytes=4))

    def test_float32_epoch_uncertainty_refuses_ambiguous_long_epochs(self):
        self.assertEqual(precise_tick(self.field(2161.921875),1/64),138363)
        for seconds,interval in((65536.,1/64),(1.,0),(1.,float('nan'))):
            with self.assertRaises(ValueError):precise_tick(self.field(seconds),interval)

    def test_many_frames_cannot_replace_missing_required_labels(self):
        entry=dict(starts=[10],focus_spans=[[12,14]]);settings=dict(minimum_frames_per_window=5)
        window=dict(requested_tick=10,rows=[dict(demo_label=t)for t in[12,12,13,14,14]])
        self.assertEqual(window_coverage([window],entry,settings)[0]['missing_labels'],[])
        window['rows']=[dict(demo_label=12)for _ in range(100)]
        with self.assertRaises(ValueError):window_coverage([window],entry,settings)
        with self.assertRaises(ValueError):window_coverage([],entry,settings)


if __name__=='__main__':unittest.main()
