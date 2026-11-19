import copy
import math
import struct
import unittest

from .source_scene_origin_v1 import origin,sample,motion
from .sampled_motion_seam_dataset_v1 import recondition,TAG
from .audit_sampled_planar_motion_v1 import checked_domains
from .audit_sampled_setter_motion_v1 import compatible_xy


class OriginDomainTests(unittest.TestCase):
    def test_native_floor_is_inclusive_and_cannot_be_widened(self):
        self.assertTrue(compatible_xy([0.,0.,3.],[1/256,-1/256,30.],1/256))
        self.assertFalse(compatible_xy([0.,0.,3.],[1/256+2**-30,0.,3.],1/256))
        with self.assertRaises(ValueError):compatible_xy([0.,0.,3.],[0.,0.,3.],1/128)
        with self.assertRaises(ValueError):compatible_xy([0.,0.,3.],[float('nan'),0.,3.],1/256)
    def fixture(self):
        position=[1.,2.,3.];blob=struct.pack('<3f',*position).hex()
        row=dict(label=1,client_frame=2,position=position,position_hex=blob)
        refusal=dict(source_snapshots=[dict(bit_exact=True)],cache_applicable=True,cache_hex=blob,prediction=dict(position_hex=blob))
        return [row],[dict(pawn_root=[1.,2.,2.9765625])],[refusal]

    def test_vertical_mismatch_is_retained_without_fitting_and_without_planar_failure(self):
        rows,raw,refusals=self.fixture();saved=copy.deepcopy(raw)
        channel,planar,residuals=checked_domains(rows,raw,refusals)
        self.assertEqual(channel,[]);self.assertEqual(planar,[])
        self.assertEqual(residuals[0]['difference'],[0.,0.,-.0234375]);self.assertTrue(rows[0]['applied_root_xy_bit_exact'])
        self.assertEqual(raw,saved);self.assertEqual(rows[0]['position'],[1.,2.,3.])

    def test_any_applied_xy_bit_mismatch_refuses(self):
        rows,raw,refusals=self.fixture();raw[0]['pawn_root'][0]=1.0000001192092896
        channel,planar,residuals=checked_domains(rows,raw,refusals)
        self.assertEqual(channel,[]);self.assertEqual(len(planar),1);self.assertFalse(rows[0]['applied_root_xy_bit_exact'])
        self.assertEqual(len(residuals),1)

    def test_source_snapshot_or_cache_z_mismatch_still_refuses(self):
        for target in ('source','cache'):
            rows,raw,refusals=self.fixture()
            if target=='source':refusals[0]['source_snapshots'][0]['bit_exact']=False
            else:refusals[0]['cache_hex']=struct.pack('<3f',1.,2.,3.000000238418579).hex()
            channel,planar,residuals=checked_domains(rows,raw,refusals)
            self.assertEqual(len(channel),1);self.assertEqual(planar,[])


class SourceOriginTests(unittest.TestCase):
    # Exact typed original-source inputs and independently captured scene/root
    # output from the retained C5 label428 alpha.25 observation.
    def fixture(self):
        values={'427':dict(fields=dict(m_cellX=34,m_cellY=26,m_cellZ=30,m_vecX=998.5171,m_vecY=868.44775,m_vecZ=632.8906)),
                '428':dict(fields=dict(m_cellX=34,m_cellY=26,m_cellZ=30,m_vecX=1001.6096,m_vecY=870.60767,m_vecZ=629.3125))}
        phase=dict(scene_sampler=dict(classification='native_scene_rotation_blend',endpoints=[137094,137095],alpha=.25,branch='primary_interpolation'),
            source_scene_sample=dict(original_source_ticks=[137094,137095],original_source_labels=[427,428],branch='primary_interpolation',
                native_scene_angles_used_as_input=False,measured_bones_used_as_input=False),measured_bones_used_for_source_aim=False)
        return phase,values

    def test_real_fractional_source_reconstruction_is_native_bit_exact(self):
        phase,values=self.fixture();result=sample(phase,values)
        self.assertEqual(result['position_hex'],'4ae9fc4432b009c58000c4c3')
        self.assertEqual(result['position'],[2023.290283203125,-2203.01220703125,-392.00390625])
        self.assertEqual(origin(values['427']['fields']),[2022.51708984375,-2203.55224609375,-391.109375])

    def test_exact_and_reset_select_source_endpoints_without_a_clock_offset(self):
        phase,values=self.fixture()
        for kind,branch in(('exact_scene_rotation_endpoint','primary_interpolation'),('native_secondary_newest_reset_candidate','secondary_newest_reset')):
            changed=copy.deepcopy(phase);changed['scene_sampler'].update(classification=kind,endpoints=[137094],branch=branch)
            changed['source_scene_sample'].update(original_source_ticks=[137094],original_source_labels=[427],branch=branch)
            self.assertEqual(sample(changed,values)['position'],origin(values['427']['fields']))

    def test_bad_source_or_native_geometry_inputs_refuse(self):
        phase,values=self.fixture();values['427']['fields']['m_vecX']=float('nan')
        with self.assertRaises(ValueError):sample(phase,values)
        phase,values=self.fixture();phase['source_scene_sample']['native_scene_angles_used_as_input']=True
        with self.assertRaises(ValueError):sample(phase,values)
        phase,values=self.fixture();phase['scene_sampler']['endpoints']=[137093,137094]
        with self.assertRaises(ValueError):sample(phase,values)

    def test_motion_uses_observed_elapsed_time_and_source_scene_yaw(self):
        a=dict(observed_time=10.);b=dict(observed_time=10.+1.25/64,source_scene_sample=dict(angles=[0,90,0]))
        result=motion(a,b,dict(position=[0,0,0]),dict(position=[3,4,0]),1/64)
        self.assertEqual(result['planar_step_per_server_tick'],4.)
        self.assertAlmostEqual(result['movement_relative_body_degrees'],math.degrees(math.atan2(4,3))-90)
        with self.assertRaises(ValueError):motion(a,a,dict(position=[0,0,0]),dict(position=[1,1,1]),1/64)


class MotionGroupingTests(unittest.TestCase):
    def fixture(self):
        phases=[dict(label=i,client_frame=100+i,observed_time=10+i/64,source_scene_sample=dict(angles=[0,0,0]))for i in range(4)]
        origins=[dict(label=i,client_frame=100+i,observed_time=10+i/64,position=[-2*i,-2*i,0])for i in range(4)]
        audit=dict(source_phase_rows=phases,epoch_proof=dict(declared_server_interval=1/64),observation={'id':'native'},source={'id':'old'},candidate={'id':'candidate'})
        proof=dict(source_origin_channel_qualified=True,all_rows_retained=True,native_positions_used_as_input=False,
                   observation=audit['observation'],source=audit['source'],candidate=audit['candidate'],rows=origins)
        row=dict(demo_label=3,previous_demo_label=2,group='pawn|weapon|bones|standing|1|state:11>11|direction:backward|sampled_relative_aim_step:5|ground_phase:landing_recovery>landing_recovery',
                 exclusion=None,source_motion={'original':True},source_kinematics=dict(planar_step_per_server_tick=4,movement_relative_body_degrees=-140),
                 metrics={'original':123},observer_time=dict(elapsed_nominal_ticks=1),movement_direction_transition=True)
        return [row],audit,proof,dict(root_step_bins=[3.5,4.5])

    def test_only_motion_grouping_changes_and_original_metrics_are_kept(self):
        args=self.fixture();saved=copy.deepcopy(args);row,=recondition(*args)
        self.assertEqual(args,saved);self.assertEqual(row['metrics'],{'original':123});self.assertEqual(row['source_kinematics'],args[0][0]['source_kinematics'])
        self.assertEqual(row['group'].split('|')[4],'0');self.assertIn('direction:right',row['group']);self.assertIn(TAG,row['group'])
        self.assertFalse(row['movement_direction_transition']);self.assertTrue(row['resident_motion_direction_transition'])

    def test_excluded_rows_are_retained_and_cannot_become_groups(self):
        args=self.fixture();args[0][0].update(group=None,exclusion='post_seek_settling')
        row,=recondition(*args);self.assertIsNone(row['group']);self.assertEqual(row['exclusion'],'post_seek_settling')

    def test_unqualified_or_misaligned_origin_proofs_refuse(self):
        args=self.fixture();args[2]['source_origin_channel_qualified']=False
        with self.assertRaises(ValueError):recondition(*args)
        args=self.fixture();args[2]['rows'][2]['client_frame']=999
        with self.assertRaises(ValueError):recondition(*args)
        args=self.fixture();args[0][0]['observer_time']['elapsed_nominal_ticks']=2
        with self.assertRaises(ValueError):recondition(*args)
        args=self.fixture();args[2].update(schema='source-sampled-planar-scene-origin-audit.v1',source_planar_motion_qualified=False)
        with self.assertRaises(ValueError):recondition(*args)
        args=self.fixture();args[2].update(schema='source-sampled-setter-compatible-motion-audit.v1',source_motion_conditioning_qualified=False)
        with self.assertRaises(ValueError):recondition(*args)


if __name__=='__main__':unittest.main()
