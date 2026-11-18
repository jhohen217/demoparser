import copy
import unittest
from .qualify_component_identity_epoch_v2 import normal_preroll


class NormalPrerollQualificationTests(unittest.TestCase):
    def fixture(self):
        source={'sha256':'A'*64};host={'sha256':'B'*64}
        witness=dict(kind='normal_demo_step_tick_preroll.2000946.v1',producer=source,start_label=10,target_label=12,
            step_ticks=2,rate=.125,observed_labels=[10,11,12],console_end_labels=['12'],ending_pause_verified=True,
            fast_seek_issued=False,measurement_label_changed=False)
        native=dict(producer=host,observer_preroll_ticks=2,seek_timescale=.125,
            samples=[dict(requested_tick=12,actual_paused_console_label=12,observer_preroll_witness=witness)])
        return native,dict(capture_host=host,normal_step=source,preroll_rate=.125),dict(starts=[12])

    def test_original_target_and_actual_normal_step_path_are_mandatory(self):
        native,design,entry=self.fixture()
        self.assertFalse(normal_preroll(native,design,entry)[0]['measurement_label_changed'])
        for field,value in [('target_label',13),('observed_labels',[10,12]),('fast_seek_issued',True),('measurement_label_changed',True)]:
            altered=copy.deepcopy(native);altered['samples'][0]['observer_preroll_witness'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):normal_preroll(altered,design,entry)


if __name__=='__main__':unittest.main()
