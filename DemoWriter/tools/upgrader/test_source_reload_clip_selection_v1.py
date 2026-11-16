import unittest

from .source_reload_clip_selection_v1 import select_source_reload_clip
from .test_viewmodel_draw_builder_v1 import resources


def reload_fixture():
    _,graph,clip=resources();prefix='actions/Actions/SM/Reload/SM/Reload0'
    graph=dict(m_skeleton=graph['m_skeleton'],m_resources=['partial.vnmclip','empty.vnmclip'],
        m_controlParameterIDs=['weapon_ammo'],m_nodes=[
            dict(_class='CNmControlParameterFloatNode::CDefinition',m_nNodeIdx=0),
            dict(_class='CNmFloatComparisonNode::CDefinition',m_nNodeIdx=1,m_nInputValueNodeIdx=0,
                 m_nComparandValueNodeIdx=-1,m_comparison='NearEqual',m_flEpsilon=0,m_flComparisonValue=0),
            dict(_class='CNmNotNode::CDefinition',m_nNodeIdx=2,m_nInputValueNodeIdx=1),
            dict(_class='CNmClipSelectorNode::CDefinition',m_nNodeIdx=3,
                 m_optionNodeIndices=[4,5],m_conditionNodeIndices=[2,1])],
        m_nodePaths=['','','',prefix+'/ReloadSelector'])
    for slot in (0,1):
        graph['m_nodes'].append(dict(_class='CNmClipNode::CDefinition',m_nNodeIdx=slot+4,
            m_nDataSlotIdx=slot,m_flSpeedMultiplier=1,m_nStartSyncEventOffset=0,
            m_nResetTimeValueNodeIdx=-1,m_nPlayInReverseValueNodeIdx=-1))
        graph['m_nodePaths'].append(prefix+('/partial_mag_reload' if slot==0 else '/empty_mag_reload'))
    return graph,{'partial.vnmclip':clip,'empty.vnmclip':dict(clip,m_flDuration=3)},prefix


class SourceReloadClipSelectionTests(unittest.TestCase):
    def test_actual_source_ammo_selects_partial_and_empty_resources(self):
        g,c,p=reload_fixture()
        self.assertEqual(select_source_reload_clip(g,c,prefix=p,ammo_before_reload=1)[0],'partial.vnmclip')
        self.assertEqual(select_source_reload_clip(g,c,prefix=p,ammo_before_reload=0)[0],'empty.vnmclip')

    def test_different_comparison_does_not_silently_pick_a_variant(self):
        g,c,p=reload_fixture();g['m_nodes'][1]['m_flComparisonValue']=1
        with self.assertRaises(ValueError):select_source_reload_clip(g,c,prefix=p,ammo_before_reload=0)

    def test_missing_ammo_and_wrong_reload_stage_are_rejected(self):
        g,c,p=reload_fixture()
        with self.assertRaises(ValueError):select_source_reload_clip(g,c,prefix=p,ammo_before_reload=None)
        with self.assertRaises(ValueError):select_source_reload_clip(g,c,prefix='ReloadSilent0',ammo_before_reload=0)


if __name__=='__main__':unittest.main()
