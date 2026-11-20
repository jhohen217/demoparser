import copy
import unittest
from unittest.mock import patch
from . import weapon_probe_schedule_2000943_v1 as target


class WeaponProbeScheduleTests(unittest.TestCase):
    def setUp(self):
        self.demo=dict(path='candidate',sha256='a')
        self.point=dict(pawn=95,pawn_wire_handle=100,tick=80,start=10,end=100,player='JohnnyIce-',
                        weapon_class='CAK47',handle=200,subclass=300,
                        source_snapshot=dict(m_iHealth=64,m_hActiveWeapon=200),
                        candidate_snapshot=dict(m_iHealth=64,m_hActiveWeapon=200))
        self.plan=dict(schema='source-derived-native-weapon-probe-windows.v1',candidate=self.demo,
                       source=dict(path='source'),timeline=dict(path='timeline'),points=[self.point],
                       covered_groups=1,source_class_subclass_groups=1,unplanned_groups=[])
        p=patch.object(target.io,'pin',side_effect=lambda p:dict(path=p));p.start();self.addCleanup(p.stop)
        p=patch.object(target,'pin_demo',side_effect=lambda p:dict(path=p));p.start();self.addCleanup(p.stop)

    def test_selects_one_window_per_group_without_losing_a_group(self):
        self.plan['points'].append(dict(self.point,tick=90))
        self.assertEqual(target.select_points(self.plan,self.demo,{95:100}),[self.point])
        self.plan['source_class_subclass_groups']=2
        with self.assertRaisesRegex(ValueError,'all declared source groups'):
            target.select_points(self.plan,self.demo,{95:100})

    def test_rejects_wrong_generation_unsafe_console_name_and_bad_source_state(self):
        for field,value in [('pawn_wire_handle',101),('player','player";quit'),('tick',101),
                            ('candidate_snapshot',dict(m_iHealth=0,m_hActiveWeapon=200))]:
            plan=copy.deepcopy(self.plan);plan['points'][0][field]=value
            with self.assertRaises(ValueError):target.select_points(plan,self.demo,{95:100})

    def test_wrong_candidate_or_changed_original_refuses_before_launch(self):
        with self.assertRaisesRegex(ValueError,'candidate differs'):
            target.select_points(self.plan,{}, {95:100})
        self.plan['source']['sha256']='changed'
        with self.assertRaisesRegex(ValueError,'source/timeline changed'):
            target.select_points(self.plan,self.demo,{95:100})

    def test_diagnostic_subset_cannot_silently_omit_an_unknown_class(self):
        other=dict(self.point,weapon_class='CWeaponAWP')
        self.assertEqual(target.filter_classes([self.point,other],['CAK47']),[self.point])
        for names in (['Unknown'],['CAK47','CAK47']):
            with self.assertRaises(ValueError):target.filter_classes([self.point,other],names)

    def test_full_source_points_preserve_roster_coverage_and_explicit_larger_extent(self):
        later=dict(self.point,pawn=96,pawn_wire_handle=101,tick=12000,start=11990,end=12010)
        self.plan.update(selection='all_source_points',points=[self.point,later])
        self.assertEqual(target.select_points(self.plan,self.demo,{95:100,96:101},maximum_tick=20000),[self.point,later])
        with self.assertRaisesRegex(ValueError,'outside the held interval'):
            target.select_points(self.plan,self.demo,{95:100,96:101})
        with self.assertRaisesRegex(ValueError,'omits a roster pawn'):
            target.select_points(self.plan,self.demo,{95:100,96:101,97:102},maximum_tick=20000)

    def test_native_identity_requires_same_held_generation_health_and_subclass(self):
        actor=dict(index=95,source_wire_handle=100,active_weapon_wire_handle=200,active_weapon_full_handle=400,
                   health=64,native_weapon_identity=dict(two_pass_equal=True,weapon_full_handle=400,
                   values=dict(m_nSubclassID=300)),pawn=dict(model_name='agents/models/sas.vmdl'),
                   weapon=dict(model_name='weapons/models/ak.vmdl'))
        target.require_probe_actor(self.point,actor)
        for field,value in [('active_weapon_wire_handle',201),('health',63),
                            ('weapon',dict(model_name='models/error.vmdl')),
                            ('native_weapon_identity',dict(two_pass_equal=True,weapon_full_handle=400,values=dict(m_nSubclassID=301)))]:
            with self.assertRaises(ValueError):target.require_probe_actor(self.point,dict(actor,**{field:value}))

    def test_subclass_override_is_separate_from_the_recorded_source(self):
        point=dict(self.point,weapon_class='CWeaponAWP')
        parent=dict(self.plan,points=[point])
        demo=dict(path='diagnostic',sha256='b')
        parent_ref=dict(path='parent')
        trial_ref=dict(path='trial')
        trial=dict(schema='single-awp-subclass-trial.2000947.v1',input_plan=parent_ref,
                   parent=self.demo,candidate=demo,probe=point,handle=200,source_subclass=300,
                   candidate_subclass=900,ordinary_creates=1,checkpoint_creates=1,
                   exact_scalar_replacements=[{},{}])
        trial_point=dict(point,candidate_subclass=900)
        plan=dict(parent,candidate=demo,points=[trial_point],subclass_trial=trial_ref)
        with patch.object(target.io,'document',side_effect=[(trial_ref,trial),(parent_ref,parent)]):
            self.assertEqual(target.select_points(plan,demo,{95:100}),[trial_point])
        with patch.object(target.io,'document',side_effect=[(trial_ref,trial),(parent_ref,parent)]):
            changed=dict(plan,points=[dict(trial_point,subclass=900)])
            with self.assertRaisesRegex(ValueError,'source plan'):
                target.select_points(changed,demo,{95:100})
        del plan['subclass_trial']
        with self.assertRaisesRegex(ValueError,'verified trial'):
            target.select_points(plan,demo,{95:100})

    def test_source_wide_roster_is_not_the_old_fixed_r22_roster(self):
        roster=[dict(pawn=i,pawn_wire_handle=i|(7<<14),player='Player_'+str(i)) for i in range(200,210)]
        plan=dict(self.plan,selection='all_source_points',source_last_packet_label=188322,
                  roster=roster,planned_pawns=list(range(200,210)),planned_match_thirds=[0,1,2])
        actors,last=target.source_plan_roster(plan)
        self.assertEqual(actors[203],203|(7<<14));self.assertEqual(last,188322)
        bad=copy.deepcopy(plan);bad['roster'][1]['pawn_wire_handle']=roster[0]['pawn_wire_handle']
        with self.assertRaisesRegex(ValueError,'Exact unique'):target.source_plan_roster(bad)


if __name__=='__main__':unittest.main()
