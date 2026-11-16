import copy
import unittest

from .source_fire_clip_selection_v1 import select_source_fire_clip
from .test_viewmodel_draw_builder_v1 import resources


def selector_fixture():
    _,g,clip=resources()
    g=dict(m_skeleton=g['m_skeleton'],m_resources=['normal.vnmclip','empty.vnmclip'],
        m_controlParameterIDs=['weapon_ammo','weapon_type','weapon_ironsight_amount'],
        m_nodes=[],m_nodePaths=[])
    def add(kind,path='',**values):
        index=len(g['m_nodes']);g['m_nodes'].append(dict(_class=kind,m_nNodeIdx=index,**values))
        g['m_nodePaths'].append(path)
        return index
    add('CNmControlParameterFloatNode::CDefinition')
    add('CNmControlParameterIDNode::CDefinition')
    add('CNmControlParameterFloatNode::CDefinition')
    add('CNmAndNode::CDefinition',m_conditionNodeIndices=[4,5])
    add('CNmIDComparisonNode::CDefinition',m_nInputValueNodeIdx=1,
        m_comparison='Matches',m_comparisionIDs=['weapon_aug','weapon_sg556'])
    add('CNmFloatComparisonNode::CDefinition',m_nInputValueNodeIdx=2,m_nComparandValueNodeIdx=-1,
        m_comparison='GreaterThanEqual',m_flEpsilon=0,m_flComparisonValue=.1)
    add('CNmNotNode::CDefinition',m_nInputValueNodeIdx=3)
    add('CNmFloatComparisonNode::CDefinition',m_nInputValueNodeIdx=0,m_nComparandValueNodeIdx=-1,
        m_comparison='NearEqual',m_flEpsilon=0,m_flComparisonValue=0)
    add('CNmNotNode::CDefinition',m_nInputValueNodeIdx=7)
    add('CNmAndNode::CDefinition',m_conditionNodeIndices=[6,8])
    add('CNmAndNode::CDefinition',m_conditionNodeIndices=[6,7])
    for state in ('ATK0','ATK2'):
        prefix='actions/Attack/SM/'+state;index=len(g['m_nodes'])
        add('CNmSelectorNode::CDefinition',prefix+'/Selector',
            m_optionNodeIndices=[index+1,index+2,index+3],m_conditionNodeIndices=[9,3,10])
        for suffix,slot in (('Shoot',0),('ShootIronsight',-1),('ShootLastBullet',1)):
            add('CNmClipNode::CDefinition',prefix+'/'+suffix,m_nDataSlotIdx=slot,
                m_flSpeedMultiplier=1,m_nStartSyncEventOffset=0,m_nResetTimeValueNodeIdx=-1,
                m_nPlayInReverseValueNodeIdx=-1)
    return g,{'normal.vnmclip':clip,'empty.vnmclip':dict(copy.deepcopy(clip),m_flDuration=1.25)}


class SourceFireClipSelectionTests(unittest.TestCase):
    def test_observed_ammo_selects_actual_resource_without_weapon_tables(self):
        g,c=selector_fixture()
        for weapon in ('weapon_tec9','weapon_hkp2000','weapon_glock'):
            self.assertEqual(select_source_fire_clip(g,c,weapon=weapon,ammo_after_shot=1)[0],'normal.vnmclip')
            resource,clip=select_source_fire_clip(g,c,weapon=weapon,ammo_after_shot=0)
            self.assertEqual(resource,'empty.vnmclip');self.assertEqual(clip['m_flDuration'],1.25)

    def test_unresolved_iron_sight_and_missing_ammo_are_rejected(self):
        g,c=selector_fixture()
        with self.assertRaises(ValueError):select_source_fire_clip(g,c,weapon='weapon_aug',ammo_after_shot=1)
        for ammo in (None,True,-1,1.0,1<<32):
            with self.subTest(ammo=ammo),self.assertRaises(ValueError):
                select_source_fire_clip(g,c,weapon='weapon_tec9',ammo_after_shot=ammo)

    def test_changed_comparison_or_different_parameter_is_not_treated_as_ammo_zero(self):
        for alter in ('epsilon','parameter','inverse','slot'):
            g,c=selector_fixture()
            if alter=='epsilon':g['m_nodes'][7]['m_flEpsilon']=.25
            elif alter=='parameter':g['m_controlParameterIDs'][0]='other_ammo'
            elif alter=='inverse':g['m_nodes'][8]['m_nInputValueNodeIdx']=5
            else:g['m_nodes'][18]['m_nDataSlotIdx']=0
            with self.subTest(alter=alter),self.assertRaises(ValueError):
                select_source_fire_clip(g,c,weapon='weapon_tec9',ammo_after_shot=0)

    def test_extra_attack_variant_cannot_be_ignored(self):
        g,c=selector_fixture();n=dict(g['m_nodes'][12],m_nNodeIdx=19)
        g['m_nodes'].append(n);g['m_nodePaths'].append('actions/Attack/SM/Unresolved/Shoot')
        with self.assertRaises(ValueError):select_source_fire_clip(g,c,weapon='weapon_tec9',ammo_after_shot=1)


if __name__=='__main__':unittest.main()
