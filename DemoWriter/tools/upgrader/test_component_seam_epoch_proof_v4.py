import copy
import unittest

from .component_seam_epoch_proof_v4 import validate_prediction_rows


class PredictionBranchAdmissionTests(unittest.TestCase):
    profile=dict(path='current-profile',bytes=1,sha256='A')

    def inputs(self,value):
        native=dict(demo_prediction_control_restored=True,demo_prediction_control=dict(name='cl_demo_predict',
            original=1,actual=value,restored=True,restored_value=1))
        row=dict(graph_fields=dict(_demo_prediction_state=dict(schema='paired-demo-prediction-state.2000946.v1',
            two_pass_equal=True,profile=self.profile,type_i16=3,value_i32=value,named_predictable_flags=dict(pawn=0,weapon=0))))
        return native,row

    def test_default_old_demo_and_disabled_genuine_share_the_nonpredictable_branch(self):
        for value in (0,1):
            native,row=self.inputs(value);validate_prediction_rows(native,[row],self.profile)

    def test_any_predictable_sample_or_missing_restoration_refuses_the_whole_dataset(self):
        native,row=self.inputs(0)
        for role in ('pawn','weapon'):
            invalid=copy.deepcopy(row);invalid['graph_fields']['_demo_prediction_state']['named_predictable_flags'][role]=1
            with self.assertRaises(ValueError):validate_prediction_rows(native,[row,invalid],self.profile)
        native['demo_prediction_control']['restored']=False
        with self.assertRaises(ValueError):validate_prediction_rows(native,[row],self.profile)
