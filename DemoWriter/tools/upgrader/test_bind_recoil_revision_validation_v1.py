import copy
import unittest

from .bind_recoil_revision_validation_v1 import validate_transition


def designs():
    parent = dict(training=[dict(starts=list(range(130)))],candidate={'sha256':'old'},
        capture_plans={},producer={},sealed_at_unix_ns=1,previous_design={},source_revision_binding={},
        eligibility={'maximum_eye_angle_step_degrees':5},calibration={'minimum_pairs_per_group':30},
        candidate_capture={'candidate_observation':'old','focus_labels':[437,455],
                           'required_focus_pairs':[[448,449],[449,450],[450,451]]},
        controls={name:dict(observation='old-'+name,starts=list(range(9)))
                  for name in ('settled-control','landing-control')})
    successor = copy.deepcopy(parent)
    successor['candidate'] = {'sha256':'new'}
    successor['candidate_capture']['candidate_observation'] = 'new'
    for name,row in successor['controls'].items():row['observation']='new-'+name
    return parent,successor


class RecoilRevisionBindingTests(unittest.TestCase):
    def test_only_new_candidate_and_destinations_are_admitted(self):
        validate_transition(*designs())

    def test_reference_scope_and_numeric_guards_cannot_be_reduced(self):
        for key,value in [('training',[dict(starts=list(range(129)))]),
                          ('eligibility',{'maximum_eye_angle_step_degrees':10}),
                          ('calibration',{'minimum_pairs_per_group':29})]:
            parent,successor=designs();successor[key]=value
            with self.assertRaises(ValueError):validate_transition(parent,successor)

    def test_both_controls_all_pairs_and_fresh_destinations_are_required(self):
        for change in ('drop_control','drop_pair','reuse_output'):
            parent,successor=designs()
            if change=='drop_control':del successor['controls']['landing-control']
            elif change=='drop_pair':successor['candidate_capture']['required_focus_pairs'].pop()
            else:successor['controls']['settled-control']['observation']=parent['controls']['settled-control']['observation']
            with self.assertRaises(ValueError):validate_transition(parent,successor)


if __name__ == '__main__':
    unittest.main()
