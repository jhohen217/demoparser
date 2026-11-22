import unittest

from .legacy_awp_scope_return_v1 import first_zoom_during_return
from .scope_input_timing_v1 import scope_change,compatible_scope_clock


def weapon(level=0,end=100,reload=False):
    return dict(m_zoomLevel=level,m_nNextSecondaryAttackTick=end,
        m_flNextSecondaryAttackTickRatio=0,m_bInReload=reload)


class ScopeInputTimingTests(unittest.TestCase):
    def test_first_awp_zoom_during_measured_return_keeps_the_action_clock(self):
        before = dict(weapon(), m_iItemDefinitionIndex=9)
        after = dict(weapon(1, 120), m_iItemDefinitionIndex=9)
        unscoped, scoped = dict(m_bIsScoped=False), dict(m_bIsScoped=True)
        options = dict(prior_phase='return', return_from='reload', zoom_event=True)
        for action in ('fire', 'reload'):
            self.assertTrue(first_zoom_during_return(before, after, unscoped, scoped,
                **dict(options, return_from=action)))
        for changes in ({'prior_phase': 'reload'}, {'return_from': 'draw'}, {'zoom_event': False}):
            self.assertFalse(first_zoom_during_return(before, after, unscoped, scoped, **dict(options, **changes)))
        for changes in ({'m_zoomLevel': 2}, {'m_iItemDefinitionIndex': 40}, {'m_bInReload': True}):
            self.assertFalse(first_zoom_during_return(before, dict(after, **changes), unscoped, scoped, **options))

    def test_secondary_cooldown_and_scope_edge_define_input_without_native_animation_state(self):
        a,b=weapon(),weapon(1,120)
        self.assertTrue(scope_change(a,b,dict(m_bIsScoped=False),dict(m_bIsScoped=True)))
        self.assertTrue(scope_change(b,weapon(2,140),dict(m_bIsScoped=True),dict(m_bIsScoped=True)))
        self.assertFalse(scope_change(a,b,dict(m_bIsScoped=False),dict(m_bIsScoped=True),action='fire'))

    def test_auto_rezoom_and_reload_forced_unzoom_are_not_secondary_inputs(self):
        self.assertFalse(scope_change(weapon(1),weapon(1),dict(m_bIsScoped=False),dict(m_bIsScoped=True)))
        self.assertFalse(scope_change(weapon(2),weapon(0,200,True),dict(m_bIsScoped=True),dict(m_bIsScoped=False)))
        self.assertFalse(scope_change(dict(weapon(1),m_fLastShotTime=10),dict(weapon(0,200),m_fLastShotTime=12),
            dict(m_bIsScoped=True),dict(m_bIsScoped=False)))

    def test_ironsight_or_looping_idle_requires_a_separate_template(self):
        graph=dict(m_controlParameterIDs=['weapon_type','weapon_ironsight_amount'],m_skeleton='test',m_resources=['idle'],
            m_nodePaths=['weapon_is_using_ironsights/ID Comparison','weapon_is_using_ironsights/Float Comparison',
                'weapon_is_using_ironsights/And','actions/Actions/SM/Idle/idle'],m_nodes=[
                dict(_class='CNmIDComparisonNode::CDefinition',m_nNodeIdx=0,m_nInputValueNodeIdx=0,m_comparison='Matches',m_comparisionIDs=['weapon_aug']),
                dict(_class='CNmFloatComparisonNode::CDefinition',m_nNodeIdx=1,m_nInputValueNodeIdx=1,m_comparison='GreaterThanEqual',m_nComparandValueNodeIdx=-1),
                dict(_class='CNmAndNode::CDefinition',m_nNodeIdx=2,m_conditionNodeIndices=[0,1]),
                dict(_class='CNmClipNode::CDefinition',m_nNodeIdx=3,m_nDataSlotIdx=0,m_flSpeedMultiplier=1,
                    m_nStartSyncEventOffset=0,m_nResetTimeValueNodeIdx=-1,m_nPlayInReverseValueNodeIdx=-1)])
        clip=dict(m_skeleton='test',m_flDuration=0,m_nNumFrames=1,m_syncTrack=dict(m_nStartEventOffset=0,
            m_syncEvents=[dict(m_startTime=dict(m_flValue=0),m_duration=dict(m_flValue=1))]))
        self.assertTrue(compatible_scope_clock(graph,'weapon_awp',dict(m_nZoomLevels=2),{'idle':clip}))
        self.assertFalse(compatible_scope_clock(graph,'weapon_aug',dict(m_nZoomLevels=1),{'idle':clip}))
        self.assertFalse(compatible_scope_clock(graph,'weapon_awp',dict(m_nZoomLevels=2),{'idle':dict(clip,m_flDuration=1)}))


if __name__=='__main__':unittest.main()
