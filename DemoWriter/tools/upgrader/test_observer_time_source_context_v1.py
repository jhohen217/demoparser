import copy
import unittest
from unittest.mock import patch
from . import test_native_label_seam_screen_v1 as legacy_tests
from .test_paired_clock_sampling_diagnostic_v1 import row as clocked_row
from .filter_source_class_audit_v1 import select_source_class,eligible_signature
from .calibrate_observer_time_seams_v2 import measured_rows


class SourceMotionContextTests(unittest.TestCase):
    def test_outside_class_angle_history_is_not_lost_when_domain_rows_are_restricted(self):
        fixture=legacy_tests.NativeLabelSeamScreenTests();fixture.setUp()
        rules=dict(fixture.rules,weapon_class='CKnife',seek_warmup_labels=0)
        rows=[]
        for label in range(9,29):
            value=copy.deepcopy(fixture.row);value['demo_label']=label
            value['label_boundary'].update(previous_demo_label=label-1,demo_label=label,
                root_relative_max_bone_step=1,root_relative_max_bone='eye_target',root_relative_max_angle_degrees=2)
            wire=2 if label<=10 else 1
            value.update(active_weapon_wire_handle=wire,source_active_weapon_wire_handle=wire,
                source_active_weapon_matches=wire==1,recorded_weapon_class='CWeaponGlock'if wire==2 else'CKnife')
            value['source_motion']['m_angEyeAngles'][1]=0 if label<10 else 90
            timing=clocked_row(label,label/64,label)
            for key in ('client_frame','elapsed_wall_seconds','graph_fields'):value[key]=timing[key]
            rows.append(value)
        raw=dict(rows=rows,observed_weapon_classes=[dict(wire_handle=1,class_name='CKnife'),dict(wire_handle=2,class_name='CWeaponGlock')],
                 source={'sha256':'source'},candidate={'sha256':'candidate'},observation={'sha256':'native'})
        selected,_=select_source_class(raw,'CKnife');count,digest=eligible_signature(raw,rules,[])
        ref=dict(path='raw-audit',sha256='raw')
        filtered=dict(raw,rows=selected,source_domain_filter=dict(full_scope_audit=ref,
            eligibility_context_requires_full_scope_audit=True,original_eligible_pairs=count,eligible_pair_content_sha256=digest))
        policy=dict(seconds_per_nominal_tick=1/64,minimum_elapsed_nominal_ticks=.25,maximum_elapsed_nominal_ticks=2,
                    maximum_clock_quantization_fraction=.05)
        with patch('tools.upgrader.calibrate_observer_time_seams_v2.document',return_value=(ref,raw)):
            result=measured_rows(filtered,rules,[],policy)
        self.assertEqual(next(row for row in result if row['demo_label']==12)['exclusion'],'recent_eye_angle_jump')
        self.assertIsNone(next(row for row in result if row['demo_label']==28)['exclusion'])


if __name__=='__main__':unittest.main()
